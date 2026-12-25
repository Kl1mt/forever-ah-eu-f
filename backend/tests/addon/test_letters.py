"""What the addon records of the auction letters (spec 12 section 6)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from tests.addon.game import Game

# In most of these tests the server does not answer: `mail.show` says what the client lists.
SETUP = """
for _, late in ipairs({ "lateInvoice", "lateSubject", "lateGoods" }) do mail.settings[late] = 0 end
game.now = 1798300800 -- 16:00:00 UTC
game.item(4306, "Silk Cloth", 150)
game.item(9809, "Old Cloak", 413)

function at(minutes, seconds) return 1798300800 + 30 * 86400 + minutes * 60 + (seconds or 0) end
function sold(ends, count)
  count = count or 8
  local letter = { type = "seller", what = "sold", item = 4306, count = count, bid = 2000 * count,
    buyout = count, dep = 360, cut = 100 * count, gold = 1900 * count + 360, goods = {},
    player = "Fremder Spieler" }
  return { letter, ends }
end
function won(ends, goods)
  local count = goods[1][2] + (goods[2] and goods[2][2] or 0)
  local letter = { type = "buyer", what = "won", item = goods[1][1], suffix = goods[1][4],
    count = count, bid = 200 * count, buyout = count, dep = 0, cut = 0, gold = 0, goods = goods,
    sender = "Horde Auction House" }
  return { letter, ends }
end
function returned(what, count, ends)
  local goods = { { 4306, count } }
  return { { what = what, item = 4306, count = count, gold = 0, goods = goods }, ends }
end
function expired(ends, count) return returned("expired", count or 12, ends) end
function fromPlayer(ends)
  local letter = { subject = "Hello", canReply = true, goods = {}, gold = 0 }
  letter.sender = "Fremder Spieler"
  return { letter, ends }
end
-- From now on letter i has `days` days left, or hides them if this is nil.
function setDaysLeft(i, days)
  local read = GetInboxHeaderInfo
  GetInboxHeaderInfo = function(index)
    local out = { read(index) }
    if index == i then out[7] = days or game.secret end
    return unpack(out, 1, 12)
  end
end
"""


@pytest.fixture
def game() -> Iterator[Game]:
    """The player stands at the mailbox."""
    game = Game(SETUP)
    game.do("CheckInbox = function() end mail.open()")
    yield game
    assert game.errors == [] and game.fields("error") == []


SILK_LINK = "item:4306::::::::29:1485:::::::"


def letters(game: Game) -> list[dict[str, Any]]:
    return game.fields("letter")


def taken(game: Game) -> list[int]:
    """The letters recorded as taken, by their place among the records of letters."""
    ids = [f"{r['s']}-{r['n']}" for r in game.records("letter")]
    return [ids.index(r["of"]) for r in game.records("taken")]


# --- which letters, and what of them ---------------------------------------------------------


def test_a_sale_letter(game: Game) -> None:
    game.do("mail.show({ sold(at(-60)) })")
    [letter] = letters(game)
    assert letter.pop("left") == pytest.approx(30 - 3600 / 86400, abs=0.00001)
    assert letter == {
        "k": "letter",
        "type": "seller",
        "what": "sold",
        "from": "Alliance Auction House",
        "name": "Silk Cloth",
        "count": 8,
        "bid": 16000,
        "buyout": 8,
        "dep": 360,
        "cut": 800,
        "gold": 15560,
        "seen": 1798300800,
    }


def test_a_purchase_in_two_slots(game: Game) -> None:
    game.do("""
        local bear = " of the Bear"
        mail.show({ won(at(0), { { 9809, 10, 12728, bear }, { 9809, 14, 12728, bear } }) })
    """)
    [letter] = letters(game)
    link, name = "item:9809::::::::29:1485::1:1:12728:::::", "Old Cloak of the Bear"
    assert letter["att"] == [[9809, link, 10, name], [9809, link, 14, name]]
    assert (letter["type"], letter["what"], letter["count"]) == ("buyer", "won", 24)
    assert (letter["name"], letter["from"]) == (name, "Horde Auction House")


@pytest.mark.parametrize("locale", ["enUS", "deDE", "zhTW"])
@pytest.mark.parametrize("what", ["expired", "cancelled", "outbid"])
def test_letters_without_an_invoice(locale: str, what: str) -> None:
    """Their subject ends with the units of a stack: "Auction expired: Silk Cloth (5)"."""
    game = Game(SETUP + f"game.locale = '{locale}'")
    game.do(f"""
        game.open("mail")
        mail.show({{ returned("{what}", 1, at(0)), returned("{what}", 5, at(-5)) }})
    """)
    name = "Deutsch: Silk Cloth" if locale == "deDE" else "Silk Cloth"
    assert len(letters(game)) == 2
    assert [r.get("count") for r in letters(game)] == [5, None]  # the older one first
    for letter in letters(game):
        assert (letter["what"], letter["name"], letter["gold"]) == (what, name, 0)
        assert letter["att"] == [[4306, SILK_LINK, letter.get("count", 1), name]]
        assert not {"type", "bid", "buyout", "dep", "cut"} & letter.keys()


def test_a_sale_that_is_not_paid_out_yet(game: Game) -> None:
    """Its type is recorded; the import never books it."""
    game.do("local s = sold(at(0)) s[1].type = 'seller_temp_invoice' mail.show({ s })")
    [letter] = letters(game)
    assert letter["type"] == "seller_temp_invoice" and "what" not in letter


@pytest.mark.parametrize(
    "change",
    [
        "canReply = true",  # a player can write any subject
        "payment = 500",
        "returned = true",
        "subject = 'Hello'",
        "subject = 'Won: Silk Cloth'",
    ],
)
def test_other_letters_are_ignored(game: Game, change: str) -> None:
    game.do(f"""
        local letter = expired(at(0))
        letter[1].sender = "Fremder Spieler"
        letter[1].{change}
        mail.show({{ letter }})
        game.run(20)
    """)
    assert game.fields() == []


def test_a_letter_with_an_invoice_counts_whatever_else_it_says(game: Game) -> None:
    game.do("local s = sold(at(0)) s[1].canReply, s[1].subject = true, 'Hello' mail.show({ s })")
    assert [r["what"] for r in letters(game)] == ["sold"]


# --- letters that have not loaded ------------------------------------------------------------


@pytest.mark.parametrize("late", ["lateInvoice", "lateSubject", "lateGoods"])
def test_a_letter_waits_until_it_has_loaded(game: Game, late: str) -> None:
    game.do(f"""
        mail.settings.{late}, mail.settings.latest = 1, 3
        mail.show({{ won(at(0), {{ {{ 4306, 5 }} }}), expired(at(-1)) }})
    """)
    # an expired auction has no invoice, so nothing of it can be late then
    assert len(letters(game)) == (1 if late == "lateInvoice" else 0)
    game.do("game.run(5)")
    assert len(letters(game)) == 2 and not any("part" in r for r in letters(game))
    assert {r["what"] for r in letters(game)} == {"won", "expired"}


@pytest.mark.parametrize(
    ("letter", "call", "place", "text"),
    [
        ("sold", "GetInboxInvoiceInfo", 2, "''"),
        ("sold", "GetInboxHeaderInfo", 4, "''"),
        ("expired", "GetInboxHeaderInfo", 4, "''"),
        ("expired", "GetInboxHeaderInfo", 4, "RETRIEVING_DATA"),
        ("expired", "GetInboxHeaderInfo", 4, "RETRIEVING_ITEM_INFO"),
        ("expired", "GetInboxHeaderInfo", 4, "AUCTION_EXPIRED_MAIL_SUBJECT:format('')"),
    ],
)
def test_what_stands_in_place_of_a_text_that_still_loads(
    game: Game, letter: str, call: str, place: int, text: str
) -> None:
    game.do(f"""
        local read, since = {call}, game.now
        {call} = function(i)
          local out = {{ read(i) }}
          if game.now < since + 1.5 then out[{place}] = {text} end
          return unpack(out, 1, 12)
        end
        function loadAgain() since = game.now end
        mail.show({{ {letter}(at(0)) }})
    """)
    assert letters(game) == []
    game.do("game.run(5)")
    assert [(r["name"], "part" in r) for r in letters(game)] == [("Silk Cloth", False)]
    game.do("game.reload() game.run(9) loadAgain() mail.open() game.run(5)")
    assert len(letters(game)) == 1 and taken(game) == []


def test_goods_behind_an_empty_slot(game: Game) -> None:
    game.do("local e = expired(at(0)) e[1].goods = { [3] = { 4306, 12 } } mail.show({ e })")
    assert [r["att"] for r in letters(game)] == [[[4306, SILK_LINK, 12, "Silk Cloth"]]]


def test_a_letter_with_neither_invoice_nor_subject_may_be_a_players(game: Game) -> None:
    game.do("""
        mail.settings.lateSubject, mail.settings.latest = 1, 1000
        first, second = expired(at(0)), expired(at(-5), 3)
        mail.show({ first, second })
        mail.show({ second })
    """)
    assert letters(game) == []


def test_a_letter_taken_before_it_has_loaded(game: Game) -> None:
    game.do("""
        mail.settings.lateInvoice, mail.settings.latest = 1, 1000
        first, second = sold(at(0)), expired(at(-5))
        mail.show({ first, second })
        mail.show({ second })
    """)
    early, late = letters(game)
    assert early["what"] == "expired" and "part" not in early
    assert (late["what"], late["name"], late["gold"], late["part"]) == (
        "sold",
        "Silk Cloth",
        15560,
        1,
    )
    assert "type" not in late and "count" not in late
    game.do("game.run(60)")
    assert len(letters(game)) == 2


def test_the_time_of_a_letter_taken_before_it_has_loaded(game: Game) -> None:
    """`seen` and `left` are of the same look: together they give the letter's end."""
    game.do("""
        mail.settings.lateInvoice, mail.settings.latest = 1, 1000
        first = sold(at(0))
        mail.show({ first }) game.run(90)
        mail.show({}) game.run(5)
    """)
    [letter] = letters(game)
    assert letter["part"] == 1
    assert abs(letter["seen"] + letter["left"] * 86400 - (1798300800 + 30 * 86400)) < 1


def test_without_its_days_left_no_letter_can_be_known_again() -> None:
    """So nothing is written but an error, and a second later the addon looks again."""
    game = Game(SETUP)
    game.do("""
        CheckInbox = function() end
        local read = GetInboxHeaderInfo
        mail.open() game.run(2)
        setDaysLeft(2, nil)
        mail.show({ expired(at(0)), expired(at(-5)) })
        GetInboxHeaderInfo = read
    """)
    assert letters(game) == []
    assert [r["text"] for r in game.fields("error")] == ["a letter without days left"]
    game.do("game.run(1.1)")
    assert len(letters(game)) == 2 and len(game.fields("error")) == 1


def test_a_players_letter_may_hide_its_days_left(game: Game) -> None:
    game.do("setDaysLeft(1, nil) mail.show({ fromPlayer(at(1)), expired(at(0)) }) game.run(60)")
    game.do("mail.show({ fromPlayer(at(1)), expired(at(0)) }) mail.show({ fromPlayer(at(1)) })")
    assert len(letters(game)) == 1 and taken(game) == [0]


def test_the_addon_looks_again_ten_times_at_most(game: Game) -> None:
    game.do("""
        looks = 0
        hooksecurefunc(_G, "GetInboxNumItems", function() looks = looks + 1 end)
        slow = sold(at(0))
        slow[1].late = 1000
        mail.show({ slow })
        game.run(60)
    """)
    assert game.do("return looks") == 11  # at once and ten times more
    game.do("game.fire('MAIL_INBOX_UPDATE') game.run(60)")
    assert game.do("return looks") == 22


# --- the same letter seen again --------------------------------------------------------------

FIVE = "{" + ", ".join(f"expired(at(-3, {seconds}))" for seconds in (40, 39, 37, 0, -60)) + "}"
OTHERS = ", ".join(f"expired(at({m}), {20 + m})" for m in range(9, 4, -1))  # newer than the rest


def test_equal_letters_are_recorded_once_each(game: Game) -> None:
    game.do(f"list = {FIVE} mail.show(list)")
    assert len(letters(game)) == 5
    game.do("game.run(180) game.fire('MAIL_INBOX_UPDATE') game.run(180) mail.close() mail.open()")
    game.do("game.run(200) mail.show(list)")  # a new list that says the same
    assert len(letters(game)) == 5 and taken(game) == []


def test_a_new_letter_beside_an_equal_one(game: Game) -> None:
    game.do("mail.show({ expired(at(0, 10)) })")
    game.do("game.run(300) mail.show({ expired(at(0, 50)), expired(at(0, 11)) })")
    assert len(letters(game)) == 2 and taken(game) == []


def test_a_letter_hidden_behind_newer_ones_is_known_again(game: Game) -> None:
    game.do(f"mail.show({{ expired(at(0, 10)) }}) game.run(300) mail.show({{ {OTHERS} }}, 6)")
    assert len(letters(game)) == 6 and taken(game) == []
    game.do(f"game.run(300) mail.show({{ {OTHERS}, expired(at(0, 12)) }})")
    assert len(letters(game)) == 6 and taken(game) == []


def test_a_letter_taken_on_another_computer_stays_remembered(game: Game) -> None:
    """A list with something new does not tell whether a letter is gone or only hidden."""
    game.do("mail.show({ expired(at(0, 9)), expired(at(0, 5)), expired(at(0)) }) game.run(300)")
    game.do("mail.show({ expired(at(9), 3), expired(at(0, 9)), expired(at(0)) })")
    [char] = game.db[b"chars"].values()
    assert len(letters(game)) == len(char[b"letters"]) == 4 and taken(game) == []


@pytest.mark.parametrize("shift", [-1.5, 0, 1])
@pytest.mark.parametrize("gap", [8.5, 6, 4])
def test_a_third_equal_letter_after_the_first_was_taken_on_another_computer(
    game: Game, gap: float, shift: float
) -> None:
    """Three shifts fit one pair each. The one nearest to 0 is right."""
    game.do("mail.show({ expired(at(0, 7)), expired(at(0)) }) game.run(300)")
    second = 7 + shift
    game.do(f"mail.show({{ expired(at(0, {second + gap})), expired(at(0, {second})) }})")
    assert len(letters(game)) == 3 and taken(game) == []


def test_two_letters_with_the_same_days_left_are_two(game: Game) -> None:
    """The second one is new, so this is another list and the third letter may only be hidden."""
    game.do("""
        first, twin, other = expired(at(-20), 1), expired(at(-20), 2), expired(at(-30), 3)
        mail.show({ first, other })
        mail.show({ twin, first })
    """)
    assert len(letters(game)) == 3 and taken(game) == []


def test_a_letter_hidden_before_it_has_loaded_is_not_lost(game: Game) -> None:
    game.do(f"""
        slow = expired(at(0))
        mail.settings.lateGoods, mail.settings.latest = 1, 1000
        mail.show({{ slow }})
        mail.settings.lateGoods = 0
        game.run(300)
        mail.show({{ {OTHERS} }}, 6)
        game.run(1000)
        mail.show({{ {OTHERS}, slow }})
    """)
    assert len(letters(game)) == 6 and not any("part" in r for r in letters(game))


def test_letters_of_one_moment_that_say_something_else_are_other_letters(game: Game) -> None:
    game.do("mail.show({ sold(at(0), 8) }) game.run(300) mail.show({ sold(at(0, 2), 5) })")
    game.do("cloak = sold(at(0), 5) cloak[1].item = 9809 game.run(300) mail.show({ cloak })")
    assert [(r["count"], r["name"]) for r in letters(game)] == [
        (8, "Silk Cloth"),
        (5, "Silk Cloth"),
        (5, "Old Cloak"),
    ]


def test_an_equal_letter_forty_seconds_later_is_another_one(game: Game) -> None:
    game.do("mail.show({ expired(at(0, 10)) }) game.run(300) mail.show({ expired(at(0, 50)) })")
    assert len(letters(game)) == 2 and taken(game) == []


def test_a_change_without_an_event_is_seen_a_second_later(game: Game) -> None:
    game.do("""
        first, second = expired(at(0)), expired(at(-5), 3)
        mail.show({ first, second })
        local fire = game.fire
        game.fire = function() end
        mail.show({ second })
        game.fire = fire
        game.run(1.1)
    """)
    assert taken(game) == [1]


def test_a_letter_that_was_taken_is_not_known_again(game: Game) -> None:
    game.do("other = expired(at(-5), 3) mail.show({ expired(at(0, 10)), other })")
    game.do("mail.show({ other })")
    assert taken(game) == [1]
    game.do("game.run(300) mail.show({ expired(at(0, 12)), expired(at(-5), 3) })")
    assert len(letters(game)) == 3 and taken(game) == [1]


def test_equal_letters_of_one_moment_at_the_end_of_the_list(game: Game) -> None:
    """640 bought are two letters of 320. The hidden one must not stand for the shown one."""
    game.do("""
        first, second = won(at(0), { { 4306, 320 } }), won(at(0), { { 4306, 320 } })
        other, newest = expired(at(5), 2), expired(at(9), 3)
        mail.show({ other, second, first }) game.run(75)
        mail.show({ newest, other, second }, 4) game.run(2) -- the first one is hidden now
        mail.show({ other, second }, 3) game.run(75) -- the player has taken the newest
        mail.show({ other, second, first })
    """)
    assert len(letters(game)) == 4 and [letters(game)[i]["count"] for i in taken(game)] == [3]


def test_equal_letters_of_one_moment_one_still_loading(game: Game) -> None:
    game.do("""
        local one, slow = won(at(0), { { 4306, 320 } }), won(at(0), { { 4306, 320 } })
        slow[1].late = 0.5
        mail.show({ slow, one }) game.run(0.1)
        mail.show({ slow }) game.run(3)
    """)
    assert len(letters(game)) == 2 and taken(game) == [0]


def test_a_loading_letter_does_not_take_the_place_of_a_known_one(game: Game) -> None:
    """The first list ended between two letters of one moment, the next one shows both."""
    game.do("""
        local one, other = expired(at(0), 12), expired(at(0), 5)
        other[1].late = 2
        mail.show({ one }, 2) game.run(70)
        mail.show({ other, one }) game.run(5)
        mail.show({ one }) game.run(5)
    """)
    assert [r["count"] for r in letters(game)] == [12, 5] and taken(game) == [1]


def test_letters_a_second_apart_one_taken_on_another_computer(game: Game) -> None:
    """The second one alone could be the first one of a list that is a second apart."""
    game.do("""
        game.run(0.05)
        first, second = expired(at(-20), 1), expired(at(-20, 1), 2)
        mail.show({ second, first }) game.run(3) mail.close() game.run(3600.7)
        mail.open() mail.show({ second }) game.run(3)
    """)
    assert len(letters(game)) == 2


@pytest.mark.parametrize("late", [2, 3, 4, 5])
def test_all_letters_of_a_new_list_are_shifted_by_the_same_time(game: Game, late: int) -> None:
    """Equal letters a second apart, one of them not loaded: "the next one" would be wrong."""
    game.do(f"late = {late}")
    game.do("""
        function list(shift)
          return { expired(at(5, shift), 2), sold(at(0, 13 + shift)), sold(at(0, 9 + shift)),
            sold(at(0, 5 + shift)), sold(at(0, 1 + shift)), expired(at(-5, shift), 3) }
        end
        mail.show(list(0))
        game.run(300)
        local new = list(-3)
        new[late][1].late = 2
        mail.show(new)
        game.run(10)
    """)
    assert len(letters(game)) == 6 and taken(game) == []


@pytest.mark.parametrize("shift", [-3.125, -0.875, 0.625, 2.125])
def test_a_shift_between_two_steps(game: Game, shift: float) -> None:
    """Five letters at equal distances: a wrong shift would fit four of them."""
    game.do(f"""
        function list(shift)
          local five = {{}}
          for i = 5, 1, -1 do five[#five + 1] = expired(at(0, 4 * i + shift)) end
          return five
        end
        mail.show(list(0))
        game.run(300)
        mail.show(list({shift}))
    """)
    assert len(letters(game)) == 5 and taken(game) == []


@pytest.mark.parametrize("shift", [-0.35, -0.25, 0, 0.25, 0.35])
def test_the_shift_of_a_row_of_letters_half_a_second_apart(game: Game, shift: float) -> None:
    """Auctions cancelled one after the other: one place further on nearly all would fit as well."""
    game.do(f"""
        function row(shift, without)
          local list = {{}}
          for i = 8, 1, -1 do
            if i ~= without then list[#list + 1] = expired(at(0, 0.5 * i + shift), i) end
          end
          return list
        end
        mail.show(row(0)) game.run(300) mail.show(row({shift}, 4))
    """)
    assert len(letters(game)) == 8 and [letters(game)[i]["count"] for i in taken(game)] == [4]


@pytest.mark.parametrize("gap", [0.1, 0.25, 0.4, 0.5])
def test_a_long_row_of_equal_letters_in_ten_new_lists(game: Game, gap: float) -> None:
    game.do(f"""
        list = {{}}
        for i = 1, 100 do list[i] = expired(at(0, -{gap} * i)) end
        for i = 1, 10 do mail.show(list) game.run(61.37) end
    """)
    assert len(letters(game)) == 100 and taken(game) == []


def ends(game: Game) -> list[float]:
    """Where the addon puts the end of the letters it remembers, the first one first."""
    [char] = game.db[b"chars"].values()
    return sorted(entry[b"ends"] for entry in char[b"letters"].values())


def test_many_new_letters_do_not_outvote_the_known_ones(game: Game) -> None:
    """Every end two seconds later, and four new letters three seconds after a known one. The
    hidden letter moves by the mean of what the known ones move."""
    game.do("mail.show({ expired(at(-20), 9) }) game.run(60)")
    game.do("mail.show({ expired(at(0), 2), expired(at(-5), 1) }, 3) game.run(60)")
    before = ends(game)
    game.do("""
        local list = { expired(at(0, 2), 2), expired(at(-5, 2), 1) }
        for i = 1, 4 do table.insert(list, 1, expired(at(0, 5), 2 + i)) end
        mail.show(list, 7)
    """)
    hidden, first, second = (new - old for new, old in zip(ends(game), before, strict=False))
    assert abs(first - 2) < 0.2 and abs(second - 2) < 0.2
    assert abs(hidden - (first + second) / 2) < 0.001


@pytest.mark.parametrize("gap", [-5, 5])
def test_of_two_shifts_that_fit_as_well_the_smaller_one_counts(game: Game, gap: int) -> None:
    game.do("mail.show({ expired(at(-20), 9) }) game.run(60)")
    game.do("mail.show({ expired(at(0), 2) }, 3) game.run(60)")
    [hidden, _] = ends(game)
    game.do(f"mail.show({{ expired(at(0), 2), expired(at(0, {gap}), 3) }}, 7)")
    assert abs(ends(game)[0] - hidden) < 0.2


def test_looks_at_the_same_list_do_not_move_a_hidden_letter(game: Game) -> None:
    game.do("mail.show({ expired(at(-20), 9) }) game.run(60) mail.show({ expired(at(0), 2) }, 3)")
    before = ends(game)
    game.do("for i = 1, 9 do game.run(3) game.fire('MAIL_INBOX_UPDATE') end")
    assert ends(game) == before


def test_newer_lists_move_the_end_of_a_hidden_letter_by_four_seconds_at_most(game: Game) -> None:
    """In each list one letter comes three seconds after one of the last: as if all had moved."""
    game.do("mail.show({ expired(at(0), 1) })")
    for i in range(1, 7):
        new = f"expired(at({9 + i}), 7), expired(at(5, {3 * i}), {1 + i})"
        game.do(f"game.run(60) mail.show({{ {new} }}, 9)")
    [char] = game.db[b"chars"].values()
    assert max(e[b"at"] is not None for e in char[b"letters"].values())
    game.do("game.run(60) mail.show({ expired(at(0), 1) }, 9)")
    assert len(letters(game)) == 13 and taken(game) == []
    [shown] = [e for e in char[b"letters"].values() if e[b"rec"].endswith(b"-1")]
    assert shown[b"at"] is None  # from here it can be four seconds again


def test_days_left_that_count_down(game: Game) -> None:
    game.do(f"mail.settings.countsDown = true list = {FIVE} mail.show(list) game.run(30)")
    game.do("for i = 1, 20 do game.run(0.37) game.fire('MAIL_INBOX_UPDATE') end")
    assert len(letters(game)) == 5 and taken(game) == []
    game.do("table.remove(list, 2) mail.show(list) game.run(5)")
    assert len(letters(game)) == 5 and len(taken(game)) == 1


def test_days_left_that_count_down_while_letters_are_taken_one_by_one(game: Game) -> None:
    game.do("""
        mail.settings.countsDown = true
        local one, two, three = expired(at(-5), 1), expired(at(-5, 0.5), 2), expired(at(-5, 1), 3)
        mail.show({ three, two, one }) game.run(1.6)
        mail.show({ two, one }) game.run(1.4)
        mail.show({ one }) game.run(3)
    """)
    assert len(letters(game)) == 3


@pytest.mark.parametrize(("players", "ours"), [(1, 1), (1, 5), (4, 1)])
def test_reading_the_letters_of_players(game: Game, players: int, ours: int) -> None:
    """In the old game a letter had three days left once it was read [A25]."""
    game.do(f"""
        local list = {{}}
        for i = 1, {players} do list[i] = fromPlayer(at(-i)) end
        for i = 1, {ours} do table.insert(list, expired(at(-60 - i), i)) end
        mail.show(list) game.run(45)
        for i = 1, {players} do setDaysLeft(i, 3) end
        game.fire("MAIL_INBOX_UPDATE") game.run(5)
    """)
    assert len(letters(game)) == ours and taken(game) == []


def test_an_auction_letter_whose_days_left_change_is_the_only_new_one(game: Game) -> None:
    game.do("""
        mail.show({ expired(at(0), 2), expired(at(-1), 3), expired(at(-2), 4) }) game.run(45)
        setDaysLeft(1, 3) game.fire("MAIL_INBOX_UPDATE") game.run(5)
    """)
    assert [r["count"] for r in letters(game)] == [4, 3, 2, 2] and taken(game) == [2]


def test_a_new_list_with_letters_of_players_only(game: Game) -> None:
    game.do("mail.show({ expired(at(0)) }) game.run(60) mail.show({ fromPlayer(at(2)) }, 9)")
    game.do("game.run(60) mail.show({ expired(at(0)) })")
    assert len(letters(game)) == 1 and taken(game) == []


@pytest.mark.parametrize("others", ["expired(at(1, 20), 3), expired(at(1, 40), 4)", "first"])
def test_a_new_letter_with_the_days_left_another_had_a_minute_ago(game: Game, others: str) -> None:
    """One number of the last list does not make this the last list."""
    game.do(f"""
        first, second = expired(at(0), 1), expired(at(1), 2)
        mail.show({{ first }}) game.run(60)
        list = {{ second, {others} }}
        mail.show(list, 9) game.run(300)
    """)
    count = 4 if others != "first" else 2
    assert len(letters(game)) == count and taken(game) == []
    game.do("mail.show(list, 9)")
    assert len(letters(game)) == count


# --- empty lists, /reload, another language --------------------------------------------------


def test_an_empty_list_means_nothing_until_this_visit_has_shown_letters(game: Game) -> None:
    game.do("list = { expired(at(0, 10)) } mail.show(list) mail.close() mail.show({})")
    game.do("mail.open() mail.show({}) game.run(5)")
    assert taken(game) == []
    game.do("mail.show(list) mail.show({})")
    assert len(letters(game)) == 1 and taken(game) == [0]
    game.do("mail.show({ expired(at(0, 12)) })")
    assert len(letters(game)) == 2


def test_two_letters_are_never_gone_at_once(game: Game) -> None:
    """A client may empty its list just before it says that the mailbox closes."""
    game.do("list = { expired(at(0), 2), expired(at(-5), 3) } mail.show(list) game.run(5)")
    game.do("mail.show({}) game.run(5) mail.show(list) game.run(5)")
    assert len(letters(game)) == 2 and taken(game) == []
    game.do("mail.show({ list[1] }) mail.show({})")
    assert [letters(game)[i]["count"] for i in taken(game)] == [3, 2]


def test_an_empty_mailbox_does_not_teach_that_the_days_left_stand_still(game: Game) -> None:
    game.do("mail.show({ expired(at(0)) }) game.run(5) mail.show({}) game.run(5)")
    game.do("game.fire('MAIL_INBOX_UPDATE') game.run(5)")
    [char] = game.db[b"chars"].values()
    assert char[b"still"] is None


def test_a_list_that_came_while_the_closed_mailbox_read_empty(game: Game) -> None:
    """Its days left count from the moment it came, not from the opening."""
    game.do(f"mail.settings.readsEmpty = true list = {FIVE} mail.show(list) game.run(3)")
    game.do("mail.close() mail.open() mail.close() game.run(57)")
    game.do("table.insert(list, 1, expired(at(1))) mail.show(list) game.run(900)")
    assert len(letters(game)) == 5
    game.do("mail.open() game.run(5)")
    assert len(letters(game)) == 6 and taken(game) == []
    assert letters(game)[-1]["seen"] == 1798300860


def test_an_update_of_the_closed_mailbox_that_brought_no_list(game: Game) -> None:
    """The days left went on all the time, so here the current time is the right one."""
    game.do("mail.settings.readsEmpty, mail.settings.countsDown = true, true game.run(0.98)")
    # they move in steps, so two looks within a sixth of a second can show the same number
    game.do("mail.show({ expired(at(0)) }) game.run(0.04) game.fire('MAIL_INBOX_UPDATE')")
    game.do("mail.close() game.run(60) game.fire('MAIL_INBOX_UPDATE')")
    game.do("game.run(900) mail.open() game.run(5)")
    assert len(letters(game)) == 1 and taken(game) == []


def test_a_letter_that_shows_the_days_left_of_a_taken_neighbour(game: Game) -> None:
    """Which does not mean that they stand still, so here too the current time is the right one."""
    game.do("""
        mail.settings.readsEmpty, mail.settings.countsDown = true, true
        local first, second = expired(at(0), 1), expired(at(0, 4), 2)
        mail.show({ second, first }) game.run(5) -- the last look was a second after the first
        mail.show({ second }) mail.close()
        game.run(60) game.fire("MAIL_INBOX_UPDATE")
        game.run(900) mail.open() game.run(5)
    """)
    assert len(letters(game)) == 2


def test_a_new_list_whose_update_was_missed(game: Game) -> None:
    """The time of an older update says nothing about it."""
    game.do(f"list = {FIVE} mail.show(list) game.run(3) mail.close() mail.open()")
    game.do("""
        game.fire('MAIL_INBOX_UPDATE') mail.close() game.run(900)
        local fire = game.fire
        game.fire = function() end
        table.insert(list, 1, expired(at(1)))
        mail.show(list)
        game.fire = fire
        mail.open()
    """)
    assert len(letters(game)) == 6 and taken(game) == []


@pytest.mark.parametrize("keeps", ["true", "false"])
def test_letters_are_known_after_a_reload(game: Game, keeps: str) -> None:
    game.do(f"mail.settings.keepsList = {keeps} list = {FIVE} mail.show(list) game.run(20)")
    game.do("game.reload() game.run(100) mail.open() game.run(5)")
    if keeps == "false":
        game.do("mail.show(list)")
    assert len(letters(game)) == 5 and taken(game) == []
    game.do("table.remove(list) mail.show(list) game.run(5)")
    assert len(letters(game)) == 5 and taken(game) == [0]


def test_a_known_letter_taken_while_its_texts_load_again(game: Game) -> None:
    game.do("""
        mail.settings.loadsAgain = true
        first, second = expired(at(0), 3), expired(at(-5))
        mail.show({ first, second }) game.run(5) game.reload()
        mail.settings.lateGoods, mail.settings.latest = 1, 1000
        mail.open() game.run(2)
        mail.show({ second }) game.run(5)
    """)
    assert [r["count"] for r in letters(game)] == [12, 3] and taken(game) == [1]


def test_letters_are_known_in_another_language(game: Game) -> None:
    game.do(f"list = {FIVE} table.insert(list, sold(at(-9))) mail.show(list) game.logout()")
    game.do("game.locale = 'deDE' game.run(60) game.start() mail.open() mail.show(list)")
    assert len(letters(game)) == 6 and taken(game) == []
    game.do("mail.show({ expired(at(9)), unpack(list) })")
    assert len(letters(game)) == 7
    assert letters(game)[-1]["name"] == "Deutsch: Silk Cloth"


def test_each_character_has_its_own_letters(game: Game) -> None:
    game.do(f"list = {FIVE} mail.show(list) game.logout() game.player.guid = 'Player-4711-0B'")
    game.do("game.start() mail.open() mail.show({ expired(at(-3, 40)) })")
    assert len(letters(game)) == 6 and taken(game) == []
    game.do("game.logout() game.player.guid = 'Player-4711-0ABCDEF1' game.start()")
    game.do("mail.open() mail.show(list)")  # back to the first one, whose letters are known
    assert len(letters(game)) == 6 and taken(game) == []


def test_a_letter_is_forgotten_two_days_after_its_end(game: Game) -> None:
    game.do("mail.show({ expired(at(0)) }) mail.close() game.run(32 * 86400 - 10)")
    game.do("game.open('mail') mail.show({ sold(at(0) + 86400 * 20) }, 2)")
    [char] = game.db[b"chars"].values()
    assert len(char[b"letters"]) == 2
    game.do("game.run(11) game.fire('MAIL_INBOX_UPDATE')")
    assert len(char[b"letters"]) == 1 and taken(game) == []


# --- privacy ---------------------------------------------------------------------------------


def test_no_name_of_another_player_reaches_the_file() -> None:
    game = Game(SETUP)
    game.do("""
        game.npc.name = "Fremder Spieler"
        for i = 1, 30 do
          local letter = (i % 3 == 0 and expired or sold)(0, i)[1]
          if i % 6 == 0 then letter.canReply, letter.sender = true, "Fremder Spieler" end
          if i % 7 == 0 then letter.subject = "Fremder Spieler: Auction won: Silk Cloth" end
          mail.send(letter)
        end
        mail.settings.lateInvoice, mail.settings.lateSubject = 0.5, 0.5
        game.npc.guid = game.secret
        game.open("auction")
        game.fire("AUCTION_HOUSE_SHOW_FORMATTED_NOTIFICATION", 4, "Fremder Spieler bought it", 7)
        game.close("auction")
        mail.open()
        game.run(1)
        mail.openAll(0.1, game.now + 60, 0)
        game.run(60)
        game.logout()
    """)
    assert len(letters(game)) > 20 and game.errors == []
    text = "".join(str(r) for r in game.records())
    assert "Fremder" not in text and b"Fremder" not in game.saved
