"""P18: purchases, from the records of the addon to entries (spec 13 sections 3.1 and 3.2)."""

from __future__ import annotations

import random
import time
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

import pytest

from fah.addon import booking
from fah.addon.interpret import interpret
from fah.addon.letters import read
from fah.addon.model import (
    ALLIANCE,
    BLACKWATER,
    DAY,
    Closed,
    Correction,
    Found,
    LedgerChange,
    NewRow,
    Note,
    Proposal,
    Tie,
    Unseen,
)
from fah.addon.purchases import purchases
from tests.addon.records import (
    AGILITY,
    ALDA,
    BAG,
    CATALOGUE,
    CLOTH,
    LEATHER,
    T0,
    TUNIC,
    Play,
    World,
    called,
    link,
)

ONE, TWO = "AAAA0001", "BBBB0002"  # the saved files of two computers
UNKNOWN = 777  # an item the tool has never seen
NEUTRAL: dict[str, Any] = {"npc": 15677, "maps": (1434, 1415)}  # Booty Bay
NOBODY = 99_999  # an auctioneer nobody knows
FROM_BLACKWATER: dict[str, Any] = {"from": "Blackwater Auction House"}
FROM_ALLIANCE: dict[str, Any] = {"from": "Alliance Auction House"}

Purchase = tuple[int, int]  # units, total


def found(world: World, guid: str = ALDA) -> Found:
    return purchases(read(world.source(), guid))[0]


def proposed(*plays: Play) -> list[Proposal]:
    """The entries in the order of time."""
    return sorted(found(World(*plays)).proposals, key=lambda p: (p.ts, p.place))


def bought(*plays: Play) -> list[Purchase]:
    return [(p.rows[0].qty, p.rows[0].total) for p in proposed(*plays)]


def only(world: World) -> Proposal:
    [entry] = found(world).proposals
    return entry


def notes(*plays: Play) -> list[Note]:
    return found(World(*plays)).notes


def seen(*records: tuple[str, dict[str, Any]]) -> Play:
    """These records one second after the other, in a visit to the faction house."""
    play = Play()
    play.open(0)
    for t, (kind, fields) in enumerate(records, 10):
        play.add(t, kind, **fields)
    return play


def buy(qty: int, item: int = CLOTH) -> tuple[str, dict[str, Any]]:
    return "buy", {"item": item, "qty": qty}


def yes(qty: int, item: int = CLOTH) -> tuple[str, dict[str, Any]]:
    return "buy_yes", {"item": item, "qty": qty}


def quote(total: int, unit: int = 959) -> tuple[str, dict[str, Any]]:
    return "quote", {"unit": unit, "total": total}


def bid(amount: int, buyout: int | None) -> tuple[str, dict[str, Any]]:
    named = {"item": BAG, "link": link(BAG), "name": "Bag"}
    return "bid", {"id": 77, "amount": amount, "buyout": buyout, **named}


def answer(auction: int) -> tuple[str, dict[str, Any]]:
    return "bid_ok", {"id": auction}


OK: tuple[str, dict[str, Any]] = ("buy_ok", {})
NO: tuple[str, dict[str, Any]] = ("buy_no", {})
NO_QUOTE: tuple[str, dict[str, Any]] = ("quote_no", {})


# --- what a booking leaves behind ---------------------------------------------------------


def book(world: World, *keys: str) -> None:
    """What the booking of these entries writes, or of all of them."""
    change = LedgerChange()
    entries = [p for p in found(world).proposals if not keys or p.key in keys]
    for p in entries:
        change.rows += [NewRow(row, p.key, "", tuple(map(Tie, p.records))) for row in p.rows]
        for c in p.changes:
            t = world.trades[c.trade_id]
            qty, total = t.qty + c.qty, t.total + c.total
            change.update[c.trade_id] = replace(
                t, qty=qty, total=total, unit_price=round(total / qty)
            )
            change.ties += [(c.trade_id, Tie(r, before={})) for r in p.records]
        change.decisions |= dict.fromkeys(p.records, "booked")
    world.apply(change)


def leave(world: World, *records: str) -> None:
    world.apply(LedgerChange(decisions=dict.fromkeys(records, "left")))


def edit(world: World, number: int, **fields: Any) -> None:
    """The user changes a trade in the trade log. It is not the addon's any more then."""
    world.trades[number] = replace(world.trades[number], source="form", **fields)


# --- the table of 3.1 ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("records", "purchase"),
    [
        pytest.param([buy(10), quote(9_590), yes(10), OK], [(10, 9_590)], id="one purchase"),
        pytest.param(
            [buy(10), quote(9_590), yes(10), OK] * 2,
            [(10, 9_590), (10, 9_590)],
            id="the same twice",
        ),
        pytest.param(
            [buy(10), yes(10), quote(9_590), OK], [(10, 9_590)], id="a quote after the click"
        ),
        pytest.param(
            [buy(10), quote(9_590), buy(5), quote(4_700, 940), yes(5), OK],
            [(5, 4_700)],
            id="another order before the first was confirmed",
        ),
        pytest.param(
            [buy(10), quote(9_590), yes(10), buy(5), NO_QUOTE, OK],
            [(10, 9_590)],
            id="another order that got no quote",
        ),
        pytest.param([buy(20), quote(19_200, 960)], [], id="never confirmed"),
        pytest.param([buy(10), quote(9_590), yes(10), NO], [], id="refused"),
        pytest.param([bid(12_000, 12_000), answer(77)], [(1, 12_000)], id="a bid at the buyout"),
        pytest.param([bid(5_000, 12_000)], [], id="a bid below the buyout"),
    ],
)
def test_a_purchase_from_what_the_window_showed(
    records: Sequence[tuple[str, dict[str, Any]]], purchase: list[Purchase]
) -> None:
    assert bought(seen(*records)) == purchase


def test_a_purchase_at_a_price_of_one() -> None:
    entry = only(World(seen(buy(10), quote(9_590), yes(10), OK)))
    assert entry.rows[0].trade(1).unit_price == 959


# --- the other sentences of 3.1 -----------------------------------------------------------


@pytest.mark.parametrize(
    ("records", "purchase"),
    [
        pytest.param(
            [buy(10), quote(9_590), yes(10), quote(9_600), OK, quote(9_700)],
            [(10, 9_600)],
            id="the last quote before the answer",
        ),
        pytest.param(
            [buy(10), quote(9_590), yes(10), buy(5), NO_QUOTE, quote(9_600), OK],
            [(10, 9_600)],
            id="a quote after another order got none",
        ),
        pytest.param(
            [buy(10), quote(9_590), buy(5), quote(4_700), yes(10), OK],
            [],
            id="a new order drops the one nobody confirmed",
        ),
        pytest.param([buy(10), quote(9_590), OK], [], id="an answer without a click"),
        pytest.param([buy(10), quote(9_590), yes(5), OK], [], id="a click for other units"),
        pytest.param([buy(10), quote(9_590), yes(10, LEATHER), OK], [], id="for other goods"),
        pytest.param(
            [buy(10), quote(9_590), yes(10), buy(5), quote(4_700), OK],
            [(10, 9_590)],
            id="a quote is that of the newest order",
        ),
        pytest.param(
            [buy(10), quote(9_590), yes(10), buy(5), quote(4_700), yes(5), OK, OK],
            [(5, 4_700), (10, 9_590)],
            id="the newest order is answered first",
        ),
        pytest.param(
            [buy(10), quote(9_590), yes(10), buy(5), quote(4_700), yes(5), NO, OK],
            [(10, 9_590)],
            id="the newest order is refused first",
        ),
        pytest.param(
            [buy(10), quote(9_590), yes(10), buy(10), quote(9_600), yes(10), OK],
            [(10, 9_600)],
            id="a click is about the newest of two equal orders",
        ),
        pytest.param([quote(9_590), buy(10), yes(10), OK], [], id="a quote before any order"),
        pytest.param(
            [buy(10), quote(9_590), yes(10), ("gold", {"gold": 5})],
            [],
            id="another record is no answer",
        ),
        pytest.param([bid(12_500, 12_000), answer(77)], [(1, 12_500)], id="above the buyout"),
        pytest.param([bid(5_000, 12_000), answer(77)], [], id="a bid that was accepted"),
        pytest.param([bid(12_000, 12_000), answer(78)], [], id="the answer to another bid"),
        pytest.param([bid(12_000, 12_000), answer(77), answer(77)], [(1, 12_000)], id="once"),
        pytest.param([bid(12_000, None), answer(77)], [], id="an auction without a buyout"),
        pytest.param([bid(12_000, 0), answer(77)], [], id="a buyout of nothing is none"),
    ],
)
def test_which_order_an_answer_belongs_to(
    records: Sequence[tuple[str, dict[str, Any]]], purchase: list[Purchase]
) -> None:
    assert bought(seen(*records)) == purchase


@pytest.mark.parametrize(("place", "house"), [({}, ALLIANCE), (NEUTRAL, BLACKWATER)])
def test_time_house_and_record_of_a_purchase(place: dict[str, Any], house: int) -> None:
    play = Play()
    play.open(0, **place)
    record = play.buy(100, 10, 9_590)
    play.bid(200, 77, 12_000, 12_000)
    play.close(300)
    first, second = found(World(play)).proposals
    assert (first.key, first.records, first.place) == (
        f"purchase:{record}",
        [record],
        (T0, 5, 0, "AAAA0001"),
    )
    assert (first.ts, second.ts) == (T0 + 102, T0 + 201)
    assert [(r.ts, r.house, r.sku, r.side) for p in (first, second) for r in p.rows] == [
        (T0 + 102, house, CLOTH, "buy"),
        (T0 + 201, house, BAG, "buy"),
    ]
    assert (first.seen, first.shown, first.ticked) == (0, 0, True)


@pytest.mark.parametrize(("after", "purchase"), [(30, [(10, 9_590)]), (31, [])])
def test_an_answer_comes_within_thirty_seconds(after: int, purchase: list[Purchase]) -> None:
    play = seen(buy(10), quote(9_590), yes(10))  # the click is at second 12
    play.add(12 + after, "buy_ok")
    assert bought(play) == purchase
    assert len(notes(play)) == (0 if purchase else 1)


def test_a_click_confirms_only_one_of_two_equal_orders() -> None:
    play = Play()
    play.open(0)
    for t, total in ((10, 9_590), (30, 9_600)):
        for kind, fields in (buy(10), quote(total), yes(10)):
            play.add(t, kind, **fields)
    play.add(31, "buy_ok")
    play.add(41, "buy_ok")  # 31 seconds after the first click
    assert bought(play) == [(10, 9_600)]


def test_a_second_click_does_not_wake_an_order_that_waits_no_more() -> None:
    play = seen(buy(10), quote(9_590), yes(10))  # the click is at second 12
    play.add(43, "buy_yes", item=CLOTH, qty=10)
    play.add(44, "buy_ok")
    assert bought(play) == []
    assert [n.reason for n in notes(play)] == ["no_answer"]


def test_an_order_without_an_answer_is_listed() -> None:
    play = Play()
    order = play.add(5, "buy", item=CLOTH, qty=10)
    play.add(6, "quote", unit=959, total=9_590)
    play.add(7, "buy_yes", item=CLOTH, qty=10)
    key = f"purchase:{order}"
    want = Note(key, "no_answer", "purchase", ALDA, T0 + 7, CLOTH, None, 10, 9_590)
    assert notes(play) == [want]
    play.add(100, "buy", item=CLOTH, qty=5)  # nobody clicked on this one
    assert notes(play) == [want]


def test_a_new_session_ends_every_order_that_waits() -> None:
    first = Play()
    first.add(5, "buy", item=CLOTH, qty=10)
    first.add(6, "quote", unit=959, total=9_590)
    first.add(7, "buy_yes", item=CLOTH, qty=10)
    second = Play(20, prev=first)
    second.add(21, "buy_ok")
    assert bought(first, second) == []
    assert [n.reason for n in notes(first, second)] == ["no_answer"]


def test_an_answer_without_a_quote_is_listed() -> None:
    play = Play()
    play.add(5, "buy", item=CLOTH, qty=10)
    play.add(6, "buy_yes", item=CLOTH, qty=10)
    record = play.add(7, "buy_ok")
    key = f"purchase:{record}"
    assert notes(play) == [Note(key, "no_quote", "purchase", ALDA, T0 + 7, CLOTH, None, 10, 0)]
    assert bought(play) == []


@pytest.mark.parametrize("reason", ["no_answer", "no_quote"])
@pytest.mark.parametrize(
    ("came", "units", "item", "listed"),
    [
        (8, 10, CLOTH, False),
        (7 + 300, 10, CLOTH, False),
        (7 - 300, 10, CLOTH, False),
        (7 + 301, 10, CLOTH, True),
        (7 - 301, 10, CLOTH, True),
        (8, 11, CLOTH, True),
        (8, 10, LEATHER, True),
    ],
)
def test_the_letter_of_an_order_answers_it(
    reason: str, came: int, units: int, item: int, listed: bool
) -> None:
    play = Play()
    play.add(5, "buy", item=CLOTH, qty=10)
    play.add(7, "buy_yes", item=CLOTH, qty=10)
    if reason == "no_quote":
        play.add(7, "buy_ok")
    play.won(9_000, came, units, 9_590, item)
    assert bought(play) == [(units, 9_590)]
    assert [n.reason for n in notes(play)] == ([reason] if listed else [])


def test_a_letter_that_belongs_to_another_purchase_answers_no_order() -> None:
    play = Play()
    play.open(0)
    play.buy(5, 10, 9_590)
    play.add(8, "buy", item=CLOTH, qty=10)
    play.add(9, "buy_yes", item=CLOTH, qty=10)
    play.won(9_000, 10, 10, 9_590)
    assert [n.reason for n in notes(play)] == ["no_answer"]


# --- the table of 3.2 ---------------------------------------------------------------------


def evening(live: Sequence[Purchase], letters: Sequence[Purchase]) -> Play:
    """Purchases of one minute, and their letters a few seconds later."""
    play = Play()
    play.open(0)
    for i, (units, total) in enumerate(live):
        play.buy(100 + 10 * i, units, total)
    for i, (units, total) in enumerate(letters):
        play.won(9_000, 105 + i, units, total)
    return play


@pytest.mark.parametrize(
    ("live", "letters", "purchase", "shown"),
    [
        pytest.param(
            [(480, 48_000)],
            [(320, 32_000), (160, 16_000)],
            [(480, 48_000)],
            [None],
            id="two letters",
        ),
        pytest.param(
            [(480, 48_000)], [(320, 32_000)], [(480, 48_000)], [320], id="one is still missing"
        ),
        pytest.param([(10, 9_590)], [(10, 9_600)], [(10, 9_600)], [None], id="the letter is right"),
        pytest.param(
            [(10, 9_590), (5, 4_700)],
            [(10, 9_590), (5, 4_700)],
            [(10, 9_590), (5, 4_700)],
            [None, None],
            id="both",
        ),
        pytest.param(
            [(10, 9_590), (5, 4_700)],
            [(5, 4_710)],
            [(10, 9_590), (5, 4_710)],
            [0, None],
            id="only one of two",
        ),
        pytest.param([], [(1, 5_000)], [(1, 5_000)], [None], id="a bid that won"),
    ],
)
def test_a_purchase_and_its_letters(
    live: Sequence[Purchase],
    letters: Sequence[Purchase],
    purchase: list[Purchase],
    shown: list[int | None],
) -> None:
    play = evening(live, letters)
    assert bought(play) == purchase
    assert [p.shown for p in proposed(play)] == shown


# --- rules 1 and 2 ------------------------------------------------------------------------


def test_records_of_a_purchase_with_its_letters() -> None:
    play = Play()
    play.open(0)
    record = play.buy(100, 480, 48_000)
    first = play.won(9_000, 105, 320, 32_000)
    second = play.won(9_000, 106, 160, 16_000)
    entry = only(World(play))
    assert (entry.key, entry.records) == (f"purchase:{record}", [record, first, second])
    assert (entry.ts, entry.seen) == (T0 + 102, 0)  # seen live: the letters do not date it
    assert entry.place == (T0, 5, 0, "AAAA0001")


@pytest.mark.parametrize(
    ("came", "total"),
    [(102 - 60, 9_600), (102 - 61, 9_590), (102 + 120, 9_600), (102 + 121, 9_590)],
)
def test_a_letter_comes_from_a_minute_before_to_two_minutes_after(came: int, total: int) -> None:
    """Out of that time it is one of what is left over, and those hold too few units to be right."""
    play = Play()
    play.open(0)
    play.buy(100, 10, 9_590)
    play.buy(130, 5, 4_700)
    play.won(9_000, came, 10, 9_600)
    assert bought(play) == [(10, total), (5, 4_700)]


def test_every_purchase_gets_the_letter_with_its_own_total() -> None:
    play = Play()
    play.open(0)
    first, second = play.buy(100, 10, 9_600), play.buy(130, 10, 9_590)
    other, own = play.won(9_000, 101, 10, 9_590), play.won(9_000, 131, 10, 9_600)
    entries = found(World(play)).proposals
    assert {p.key: p.records for p in entries} == {
        f"purchase:{first}": [first, own],
        f"purchase:{second}": [second, other],
    }


def test_equal_letters_go_to_equal_purchases_in_the_order_of_time() -> None:
    play = Play()
    play.open(0)
    first, second = play.buy(100, 10, 9_590), play.buy(110, 10, 9_590)
    one, two = play.won(9_000, 103, 10, 9_590), play.won(9_000, 104, 10, 9_590)
    assert [p.records for p in found(World(play)).proposals] == [[first, one], [second, two]]


def test_the_order_of_time_is_not_that_of_the_sessions() -> None:
    """The clocks of two computers are not the same."""
    one, two = Play(), Play(50, db=TWO)
    one.open(0)
    late = one.buy(110, 10, 9_590)
    two.open(60)
    early = two.buy(100, 10, 9_590)
    letters = [one.won(9_000, 113, 10, 9_590), one.won(9_000, 114, 10, 9_590)]
    entries = found(World(one, two)).proposals
    assert [p.records for p in entries] == [[early, letters[0]], [late, letters[1]]]


@pytest.mark.parametrize(
    ("letters", "own"),
    [
        pytest.param([(10, 9_000), (10, 9_600), (10, 9_700)], [1], id="the closest total"),
        pytest.param([(10, 9_580), (10, 9_600)], [0], id="of two as close the earlier one"),
        pytest.param([(4, 3_800), (6, 5_790), (10, 9_590)], [2], id="one letter with the total"),
        pytest.param([(4, 3_800), (6, 5_790), (10, 9_500)], [0, 1], id="the total before all else"),
        pytest.param([(4, 3_800), (6, 5_780), (10, 5_000)], [2], id="one letter before several"),
        pytest.param(
            [(5, 4_800), (3, 2_000), (5, 4_800), (2, 2_800)],
            [1, 2, 3],
            id="letters in a row before others",
        ),
        pytest.param(
            [(5, 4_000), (5, 4_800), (5, 4_800), (5, 1_000)], [1, 2], id="a row with a closer total"
        ),
        pytest.param(
            [(3, 3_000), (4, 3_590), (3, 3_000), (11, 1), (5, 4_790), (5, 4_800)],
            [4, 5],
            id="of two rows as close the shorter one",
        ),
        pytest.param([(5, 4_800), (11, 1), (5, 4_790)], [0, 2], id="with another one in between"),
        pytest.param(
            [(5, 4_000), (11, 1), (2, 1_900), (11, 1), (5, 4_000), (11, 1), (3, 3_700)],
            [0, 2, 6],
            id="the closest total of them",
        ),
        pytest.param(
            [(4, 4_000), (11, 1), (3, 3_000), (11, 1), (6, 5_600), (11, 1), (3, 2_600)],
            [0, 4],
            id="of two as close the fewer letters",
        ),
        pytest.param(
            [(5, 4_800), (11, 1), (5, 4_800), (11, 1), (5, 4_800)],
            [0, 2],
            id="of those the earliest",
        ),
    ],
)
def test_which_letters_a_purchase_gets(letters: Sequence[Purchase], own: list[int]) -> None:
    play = Play()
    play.open(0)
    record = play.buy(100, 10, 9_590)
    ids = [play.won(9_000, 103 + i, *letter) for i, letter in enumerate(letters)]
    [entry] = [p for p in found(World(play)).proposals if p.records[0] == record]
    assert entry.records == [record, *(ids[i] for i in own)]
    assert entry.rows[0].total == sum(letters[i][1] for i in own)


def test_letters_in_a_row_are_those_that_follow_each_other_in_time() -> None:
    """Not in the distance from the purchase: the first and the last one are only nearly equal."""
    play = Play()
    play.open(0)
    record = play.buy(100, 10, 9_590)
    play.won(9_000, 95, 7, 6_000)
    play.won(9_000, 103, 1, 950)
    own = [play.won(9_000, 104, 3, 3_000), play.won(9_000, 105, 4, 3_000)]
    own.append(play.won(9_000, 106, 3, 3_590))
    [entry] = [p for p in found(World(play)).proposals if p.records[0] == record]
    assert entry.records == [record, *own]


def test_of_equal_ways_the_earliest_letters_count() -> None:
    """And not those that are nearest to the purchase."""
    play = Play()
    play.open(0)
    record = play.buy(100, 10, 9_590)
    letters = {50: (5, 4_800), 60: (11, 1), 70: (5, 4_800), 80: (11, 1), 101: (5, 4_800)}
    ids = {came: play.won(9_000, came, *letter) for came, letter in letters.items()}
    [entry] = [p for p in found(World(play)).proposals if p.records[0] == record]
    assert entry.records == [record, ids[50], ids[70]]


@pytest.mark.parametrize("own", [[(10, 9_590)], [(4, 3_800), (6, 5_790)]])
def test_dozens_of_letters_before_a_purchase_do_not_hide_its_own(own: Sequence[Purchase]) -> None:
    play = Play()
    play.open(0)
    record = play.buy(100, 10, 9_590)
    for i in range(55):
        play.won(9_000, 45 + i, 11, 1_000)
    ids = []
    for i, letter in enumerate(own):
        ids.append(play.won(9_000, 103 + 2 * i, *letter))
        play.won(9_000, 104 + 2 * i, 11, 1_000)
    [entry] = [p for p in found(World(play)).proposals if p.records[0] == record]
    assert entry.records == [record, *ids]


def test_a_letter_with_the_units_of_one_purchase_is_no_part_of_another() -> None:
    play = Play()
    play.open(0)
    first, second = play.buy(100, 10, 9_590), play.buy(110, 6, 5_790)
    play.won(9_000, 113, 4, 3_800)
    own = play.won(9_000, 114, 6, 5_790)
    entries = proposed(play)
    assert [p.records for p in entries] == [[first], [second, own]]
    assert [p.shown for p in entries] == [4, None]


def test_two_purchases_whose_letters_come_mixed() -> None:
    play = Play()
    play.open(0)
    first, second = play.buy(100, 30, 3_000), play.buy(102, 30, 4_500)
    letters = [(10, 1_000), (12, 1_800), (20, 2_000), (18, 2_700)]
    ids = [play.won(9_000, 103 + i, *letter) for i, letter in enumerate(letters)]
    assert [p.records for p in found(World(play)).proposals] == [
        [first, ids[0], ids[2]],
        [second, ids[1], ids[3]],
    ]


def test_a_letter_of_another_house_is_that_of_another_purchase() -> None:
    play = Play()
    play.open(0)
    play.buy(100, 10, 9_590)
    play.won(9_000, 103, 10, 9_590, **FROM_BLACKWATER)
    entries = proposed(play)
    assert [(p.rows[0].house, p.shown) for p in entries] == [(ALLIANCE, 0), (BLACKWATER, None)]


def test_purchases_and_letters_of_other_goods_do_not_mix() -> None:
    play = Play()
    play.open(0)
    play.buy(100, 10, 9_590)
    play.won(9_000, 103, 10, 9_600, LEATHER)
    assert bought(play) == [(10, 9_590), (10, 9_600)]


# --- rule 3 -------------------------------------------------------------------------------


def test_letters_with_more_units_are_one_purchase_at_the_time_of_the_first() -> None:
    """A purchase nobody saw lies among them, and the letters do not tell which one."""
    play = Play()
    play.open(0)
    first, second = play.buy(100, 10, 9_590), play.buy(110, 5, 4_700)
    letters = [play.won(9_000, 80, 8, 7_000), play.won(9_000, 90, 12, 12_000)]
    entry = only(World(play))
    assert (entry.ts, entry.records) == (T0 + 102, [first, second, *letters])
    assert (entry.rows[0].qty, entry.rows[0].total, entry.shown) == (20, 19_000, None)


def test_letters_with_the_units_of_two_purchases_are_right_too() -> None:
    play = Play()
    play.open(0)
    play.buy(100, 10, 9_590)
    play.buy(110, 5, 4_700)
    play.won(9_000, 113, 15, 14_000)
    assert bought(play) == [(15, 14_000)]


@pytest.mark.parametrize(
    ("times", "came", "alone"),
    [
        ((100, 400, 700), 1_002, 0),  # each at most five minutes from the next
        ((100, 400, 700), 1_003, 3),
        ((100, 401, 700), 1_002, 1),
        ((1_000, 1_300), 702, 0),  # the chain grows back too
        ((1_000, 1_300), 701, 2),
    ],
)
def test_what_is_left_over_is_joined_from_one_to_the_next(
    times: Sequence[int], came: int, alone: int
) -> None:
    """`alone`: the purchases that the letter is too far away from."""
    play = Play()
    play.open(0)
    for t in times:
        play.buy(t, 10, 9_590)
    play.won(9_000, came, 35, 30_000)
    assert sorted(bought(play)) == [(10, 9_590)] * alone + [(35, 30_000)]


def test_the_chain_passes_over_what_belongs_to_another_house() -> None:
    play = Play()
    play.open(0)
    play.buy(100, 10, 9_590)
    play.won(9_000, 300, 7, 7_000, **FROM_BLACKWATER)
    play.won(9_000, 350, 12, 11_000)
    assert bought(play) == [(12, 11_000), (7, 7_000)]
    play = Play()  # and what lies behind it is too far away
    play.open(0)
    play.buy(100, 10, 9_590)
    play.won(9_000, 300, 7, 7_000, **FROM_BLACKWATER)
    play.won(9_000, 500, 12, 11_000)
    assert bought(play) == [(10, 9_590), (7, 7_000), (12, 11_000)]


def test_a_purchase_is_not_joined_a_second_time() -> None:
    """The letter is of another house than the first one, but the second has none itself."""
    play = Play()
    play.open(0)
    first = play.buy(100, 10, 9_590)
    play.close(110)
    play.open(400, npc=NOBODY, maps=None)
    second = play.buy(410, 10, 9_600)
    letter = play.won(9_000, 300, 12, 11_000, **FROM_BLACKWATER)
    entries = proposed(play)
    assert [p.records for p in entries] == [[first], [second, letter]]
    assert [p.shown for p in entries] == [0, None]


def test_too_few_letters_show_the_units_of_one_purchase_after_the_other() -> None:
    play = Play()
    play.open(0)
    for t in (100, 110, 120):
        play.buy(t, 10, 9_590)
    play.won(9_000, 104, 6, 5_000)
    play.won(9_000, 105, 9, 8_000)
    reading = read(World(play).source(), ALDA)
    entries, unseen = purchases(reading)
    assert [(p.rows[0].qty, p.rows[0].total) for p in entries.proposals] == [(10, 9_590)] * 3
    assert [p.shown for p in entries.proposals] == [None, 5, 0]
    assert [len(p.records) for p in entries.proposals] == [1, 1, 1]  # the letters stay open
    assert unseen == [Unseen(ALDA, CLOTH, 5, T0 + 112), Unseen(ALDA, CLOTH, 10, T0 + 122)]


def test_a_letter_shows_units_of_one_house_only() -> None:
    """Both purchases lie near it, and it does not say which house it came from."""
    play = Play()
    play.open(0)
    play.buy(100, 10, 9_590)
    play.close(110)
    play.open(120, **NEUTRAL)
    play.buy(130, 10, 9_600)
    play.won(9_000, 140, 3, 2_900)
    assert [(p.rows[0].house, p.shown) for p in proposed(play)] == [(ALLIANCE, 3), (BLACKWATER, 0)]


def test_a_letter_that_shows_only_a_part_tells_the_house_too() -> None:
    play = Play()
    play.open(0, npc=NOBODY, maps=None)
    play.buy(100, 480, 48_000)
    play.won(9_000, 103, 320, 32_000, **FROM_BLACKWATER)
    entry = only(World(play))
    assert (entry.rows[0].house, entry.questions, entry.shown) == (BLACKWATER, [], 320)


def test_one_of_several_letters_tells_the_house() -> None:
    play = Play()
    play.open(0, npc=NOBODY, maps=None)
    play.buy(100, 480, 48_000)
    play.won(9_000, 103, 320, 32_000)
    play.won(9_000, 104, 160, 16_000, **FROM_BLACKWATER)
    entry = only(World(play))
    assert (entry.rows[0].house, entry.questions, entry.shown) == (BLACKWATER, [], None)


# --- letters of an order without an answer, or of a bid -----------------------------------


def unanswered(units: int, total: int) -> Play:
    """The window closed before the server answered."""
    play = Play()
    play.open(0)
    for t, (kind, fields) in enumerate((buy(units), quote(total), yes(units)), 5):
        play.add(t, kind, **fields)
    return play


def test_the_letter_of_an_unanswered_order_joins_no_other_purchase() -> None:
    """20 were ordered, their letter came at once, and three more were bought a minute later."""
    play = unanswered(20, 400)
    letter = play.won(80, 9, 20, 400)
    play.buy(60, 3, 66)
    assert bought(play) == [(20, 400), (3, 66)]
    assert proposed(play)[0].records == [letter]
    assert notes(play) == []


def test_several_letters_answer_a_large_order() -> None:
    play = unanswered(480, 9_600)
    play.won(80, 9, 320, 6_400)
    play.won(80, 10, 160, 3_200)
    assert bought(play) == [(480, 9_600)]
    assert notes(play) == []


def test_the_letter_of_a_bid_without_a_name_joins_no_other_purchase() -> None:
    """The client could not describe that auction. Another one was bought soon after it."""
    play = Play()
    play.open(0)
    play.add(5, "bid", id=77, amount=9_441)
    play.add(6, "bid_ok", id=77)
    play.bid(200, 78, 6_508, 6_508, BAG)
    play.won(210, 6, 1, 9_441, BAG, buyout=9_441)
    assert bought(play) == [(1, 9_441), (1, 6_508)]


# --- rules 4 and 5, houses ----------------------------------------------------------------


def test_time_and_record_of_a_letter_alone() -> None:
    play = Play()
    letter = play.won(9_000, 5_000, 10, 9_600, **FROM_ALLIANCE)
    entry = only(World(play))
    assert (entry.key, entry.records) == (f"purchase:{letter}", [letter])
    assert (entry.ts, entry.seen, entry.shown) == (T0 + 5_000, T0 + 9_000, None)
    assert (entry.rows[0].ts, entry.rows[0].house, entry.ticked) == (T0 + 5_000, ALLIANCE, True)


def test_a_purchase_alone_waits_for_its_letter() -> None:
    play = Play()
    play.open(0)
    play.buy(100, 10, 9_590)
    entries, unseen = purchases(read(World(play).source(), ALDA))
    assert [(p.shown, p.ticked) for p in entries.proposals] == [(0, True)]
    assert unseen == [Unseen(ALDA, CLOTH, 10, T0 + 102)]


@pytest.mark.parametrize(
    ("amount", "item", "bonus", "house"),
    [
        (5_000, TUNIC, AGILITY, BLACKWATER),
        (5_001, TUNIC, AGILITY, ALLIANCE),  # not the bid that won: the visit decides
        (5_000, BAG, "", ALLIANCE),
    ],
)
def test_a_bid_that_won_tells_the_house(amount: int, item: int, bonus: str, house: int) -> None:
    play = Play()
    play.open(0, **NEUTRAL)
    play.bid(10, 77, amount, 12_000, item, bonus=bonus)
    play.close(60)
    play.open(7_000)
    play.won(9_000, 7_100, 1, 5_000, TUNIC, bonus=AGILITY, name=called(TUNIC, AGILITY))
    play.close(9_100)
    assert only(World(play)).rows[0].house == house


def test_the_newest_earlier_bid_counts() -> None:
    play = Play()
    play.open(0)
    play.bid(10, 77, 5_000, 12_000)
    play.close(60)
    play.open(100, **NEUTRAL)
    play.bid(110, 78, 5_000, 12_000)
    play.close(160)
    play.won(9_000, 7_100, 1, 5_000, BAG)
    play.open(9_100)
    play.bid(9_110, 79, 5_000, 12_000)
    assert only(World(play)).rows[0].house == BLACKWATER
    # A bid at the buyout wins at once, and nobody may have seen its answer.
    play.won(9_200, 9_110, 1, 5_000, BAG)
    assert [p.rows[0].house for p in proposed(play)] == [BLACKWATER, ALLIANCE]


@pytest.mark.parametrize(
    ("came", "house"),
    [
        (130, BLACKWATER),  # the visit runs from second 65 to 190
        (60, BLACKWATER),  # the minute in which it began
        (239, BLACKWATER),  # the minute in which it ended
        (59, None),
        (240, None),
    ],
)
def test_the_visit_open_at_that_minute_tells_the_house(came: int, house: int | None) -> None:
    play = Play()
    play.open(65, **NEUTRAL)
    play.close(190)
    play.won(9_000, came, 1, 5_000, BAG)
    play.open(9_000)
    assert only(World(play)).rows[0].house == house


@pytest.mark.parametrize(("came", "house"), [(127, BLACKWATER), (130, ALLIANCE), (131, ALLIANCE)])
def test_of_two_visits_of_one_minute_the_one_that_began_last_counts(came: int, house: int) -> None:
    play = Play()
    play.open(65, **NEUTRAL)
    play.close(125)
    play.open(130)
    play.close(190)
    play.won(9_000, came, 1, 5_000, BAG)
    assert only(World(play)).rows[0].house == house


def test_the_letter_decides_against_the_visit() -> None:
    play = Play()
    play.open(0)
    play.won(9_000, 100, 1, 5_000, BAG, **FROM_BLACKWATER)
    assert only(World(play)).rows[0].house == BLACKWATER


def test_a_visit_of_an_unknown_house_is_one_question() -> None:
    """For a purchase, a bid that won and a letter that came in it: one answer is for all."""
    play = Play()
    visit = play.open(0, npc=NOBODY, maps=None)
    play.buy(10, 10, 9_590)
    play.bid(20, 77, 5_000, 12_000)
    play.close(300)
    play.won(9_000, 200, 5, 700, LEATHER)
    play.won(9_000, 8_000, 1, 5_000, BAG)
    entries = found(World(play)).proposals
    assert [p.rows[0].house for p in entries] == [None] * 3
    assert {q.id for p in entries for q in p.questions} == {f"house:{visit}"}
    asked = {(q.what, q.choices, q.guid, q.ts == p.ts) for p in entries for q in p.questions}
    assert asked == {("house", (ALLIANCE, BLACKWATER), ALDA, True)}
    assert {q.name for p in entries for q in p.questions} == {None, "Leather", "Bag"}
    assert not any(p.ticked for p in entries)


def test_without_a_visit_the_name_is_the_cause_of_the_question() -> None:
    play = Play()
    play.won(9_000, 5_000, 10, 9_600)
    play.won(9_000, 8_000, 5, 4_700)
    play.won(9_000, 8_000, 5, 4_700, BAG)
    ids = [q.id for p in found(World(play)).proposals for q in p.questions]
    assert ids == [f"house:{ALDA}:cloth"] * 2 + [f"house:{ALDA}:bag"]


def test_without_a_name_every_entry_asks_for_itself() -> None:
    play = Play()  # its `open` was lost
    record = play.buy(10, 10, 9_590)
    [question] = only(World(play)).questions
    assert (question.id, question.name) == (f"house:{record}", None)
    letter = play.won(9_000, 13, 10, 9_590, name=None)
    entry = only(World(play))
    assert (entry.records, entry.questions) == ([record, letter], [question])


def test_a_purchase_outside_of_any_visit_has_the_house_of_its_letter() -> None:
    play = Play()
    play.buy(10, 10, 9_590)
    play.won(9_000, 13, 10, 9_590, **FROM_BLACKWATER)
    entry = only(World(play))
    assert (entry.rows[0].house, entry.questions) == (BLACKWATER, [])


def test_the_house_of_a_purchase_is_that_of_its_own_visit() -> None:
    """Not that of another one of the same minute; and of two purchases the first one's."""
    play = Play()
    play.open(0)
    play.close(5)
    record = play.buy(10, 10, 9_590)  # its `open` was lost
    [question] = only(World(play)).questions
    assert question.id == f"house:{record}"
    play = Play()
    visit = play.open(0, npc=NOBODY, maps=None)
    play.buy(10, 10, 9_590)
    play.close(20)
    play.open(30)
    play.buy(40, 5, 4_700)
    play.won(9_000, 50, 15, 14_000)  # for both
    [question] = only(World(play)).questions
    assert question.id == f"house:{visit}"


def test_without_blackwater_an_unknown_house_is_the_home_house() -> None:
    play = Play()
    play.open(0, npc=NOBODY, maps=None)
    play.buy(10, 10, 9_590)
    play.won(9_000, 5_000, 5, 4_700)
    entries = found(World(play, asks_house=False)).proposals
    assert [(p.rows[0].house, p.questions) for p in entries] == [(ALLIANCE, []), (ALLIANCE, [])]


# --- letters that are no purchase ---------------------------------------------------------


@pytest.mark.parametrize(
    ("inside", "count"),
    [
        ("Cloth", 1),
        ("Leather", 0),  # its goods came back, and it carries the text of another letter
        (None, 1),  # an empty name proves nothing
    ],
)
def test_a_letter_with_a_wrong_text_is_no_purchase(inside: str | None, count: int) -> None:
    play = Play()
    play.won(9_000, 5_000, 20, 9_600, inside=inside)
    play.records[-1]["att"][0][3] = inside
    assert len(bought(play)) == count
    assert notes(play) == []


def test_a_letter_that_says_outbid_is_nothing() -> None:
    play = Play()
    play.letter(9_000, 5_000, what="outbid", name="Bag", gold=5_000)
    assert found(World(play)) == Found()


@pytest.mark.parametrize(
    ("fields", "units", "total"),
    [
        ({"goods": []}, 10, 9_600),
        ({"count": 0, "goods": [(CLOTH, 10)]}, 0, 9_600),
        ({"bid": None}, 10, 0),
        ({"type": None, "bid": None}, 10, 0),  # only the subject tells that it is one
    ],
)
def test_a_letter_taken_before_it_was_loaded_is_listed(
    fields: dict[str, Any], units: int, total: int
) -> None:
    play = Play()
    given: dict[str, Any] = {"count": 10, "bid": 9_600, "goods": [(CLOTH, 10)], "part": 1}
    given |= {"type": "buyer"} | fields
    record = play.letter(9_000, 5_000, what="won", name="Cloth", **given)
    if units == 0:
        play.records[-1]["att"][0][2] = None
    sku = None if fields == {"goods": []} else CLOTH
    want = Note(
        f"purchase:{record}", "not_loaded", "purchase", ALDA, T0 + 5_000, sku, "Cloth", units, total
    )
    world = World(play)
    assert found(world) == Found(notes=[want])
    leave(world, record)
    assert found(world) == Found()


def test_units_inside_count_when_the_letter_names_none() -> None:
    play = Play()
    play.won(9_000, 5_000, 0, 9_600, goods=[(CLOTH, 7), (CLOTH, 3)])
    assert bought(play) == [(10, 9_600)]


# --- goods the tool has never seen --------------------------------------------------------


def test_goods_without_a_sku_wait_and_are_tried_again() -> None:
    play = Play()
    play.open(0)
    play.add(10, "buy", item=UNKNOWN, qty=10)
    play.add(10, "quote", unit=959, total=9_590)
    play.add(11, "buy_yes", item=UNKNOWN, qty=10)
    record = play.add(12, "buy_ok")
    named = {"item": UNKNOWN, "link": link(UNKNOWN), "name": "Strange thing"}
    play.add(20, "bid", id=77, amount=500, buyout=500, **named)
    other = play.add(21, "bid_ok", id=77)
    world = World(play)
    first = Note(f"purchase:{record}", "item", "purchase", ALDA, T0 + 12, None, None, 10, 9_590)
    want = [first, replace(first, key=f"purchase:{other}", ts=T0 + 21, qty=1, total=500)]
    want[1] = replace(want[1], name="Strange thing")
    entries, unseen = purchases(read(world.source(), ALDA))
    assert (entries, unseen) == (Found(notes=want), [])
    world.catalogue = replace(
        CATALOGUE, skus={**CATALOGUE.skus, (UNKNOWN, ""): 700}, items={**CATALOGUE.items, 700: 777}
    )
    entries = found(world)
    assert [p.rows[0].sku for p in entries.proposals] == [700, 700]
    assert entries.notes == []


def test_a_bid_that_names_no_goods_is_nothing() -> None:
    play = Play()
    play.open(0)
    play.add(20, "bid", id=77, amount=500, buyout=500, name="Strange thing")
    play.add(21, "bid_ok", id=77)
    assert found(World(play)) == Found()


def test_a_letter_with_unknown_goods_confirms_their_purchase() -> None:
    play = Play()
    play.open(0)
    play.add(10, "buy", item=UNKNOWN, qty=10)
    play.add(10, "quote", unit=959, total=9_590)
    play.add(11, "buy_yes", item=UNKNOWN, qty=10)
    record = play.add(12, "buy_ok")
    slots = [[UNKNOWN, link(UNKNOWN), 10, "Strange thing"]]
    text = {"type": "buyer", "what": "won", "name": "Strange thing", "gold": 0}
    left = round(30 - 8_900 / DAY, 5)
    play.add(9_000, "letter", **text, count=10, bid=9_600, seen=T0 + 9_000, left=left, att=slots)
    [note] = notes(play)
    assert note.key == f"purchase:{record}"
    assert (note.name, note.qty, note.total, note.ts) == ("Strange thing", 10, 9_600, T0 + 12)


def test_the_window_names_goods_that_a_letter_does_not() -> None:
    play = Play()
    play.open(0)
    named = {"item": UNKNOWN, "link": link(UNKNOWN), "name": "Strange thing"}
    play.add(20, "bid", id=77, amount=500, buyout=500, **named)
    play.add(21, "bid_ok", id=77)
    text: dict[str, Any] = {"type": "buyer", "what": "won", "count": 1, "bid": 510}
    play.letter(9_000, 22, goods=[(UNKNOWN, 1)], inside="Strange thing", **text)
    [note] = notes(play)
    assert (note.name, note.qty, note.total, note.ts) == ("Strange thing", 1, 510, T0 + 21)


# --- two files ----------------------------------------------------------------------------


def test_the_copy_of_a_letter_gets_the_same_decision() -> None:
    one, two = Play(), Play(40_000, db=TWO)
    first = one.won(9_000, 5_000, 10, 9_600, **FROM_ALLIANCE)
    copy = two.won(41_000, 5_000, 10, 9_600, **FROM_ALLIANCE)
    entry = only(World(one, two))
    assert entry.records == [first, copy]
    world = World(one)
    book(world)
    world.add(two)
    assert found(world) == Found(shares={copy: first})


def test_the_copy_of_a_letter_that_was_left_out_is_left_out_too() -> None:
    """Not booked as the purchase is: then nobody would know that its money is missing."""
    play, _, world = booked_live()
    letter = play.won(9_000, 103, 10, 9_600)
    world.add(play)
    leave(world, letter)
    two = Play(40_000, db=TWO)
    copy = two.won(41_000, 103, 10, 9_600)
    world.add(two)
    assert found(world).shares == {copy: letter}


# --- later news ---------------------------------------------------------------------------


def booked_live(units: int = 10, total: int = 9_590) -> tuple[Play, str, World]:
    """A purchase that was booked before its letter came."""
    play = Play()
    play.open(0)
    record = play.buy(100, units, total)
    play.close(200)
    world = World(play)
    book(world)
    return play, record, world


def test_a_letter_that_confirms_a_booked_purchase_changes_nothing() -> None:
    play, record, world = booked_live()
    assert found(world) == Found()
    letter = play.won(9_000, 103, 10, 9_590)
    world.add(play)
    assert found(world) == Found(shares={letter: record})


def test_only_the_difference_is_proposed() -> None:
    play, _, world = booked_live()
    letter = play.won(9_000, 103, 10, 9_600)
    world.add(play)
    entry = only(world)
    assert (entry.kind, entry.key) == ("correction", f"correction:{letter}")
    assert (entry.records, entry.ts, entry.place[1]) == ([letter], T0 + 102, 7)
    assert (entry.rows, entry.changes) == ([], [Correction(1, 0, 10)])
    assert found(world).shares == {}
    book(world)
    assert world.rows() == [("buy", ALLIANCE, CLOTH, 10, 9_600, 0)]
    assert found(world) == Found()


def test_an_edited_trade_keeps_the_rest() -> None:
    play, _, world = booked_live()
    edit(world, 1, qty=8, total=7_000, unit_price=875)
    play.won(9_000, 103, 10, 9_600)
    world.add(play)
    book(world)
    assert world.rows() == [("buy", ALLIANCE, CLOTH, 8, 7_010, 0)]


def test_an_edited_trade_stays_when_the_letter_confirms_the_purchase() -> None:
    play, record, world = booked_live()
    edit(world, 1, qty=8, total=7_000, unit_price=875)
    letter = play.won(9_000, 103, 10, 9_590)
    world.add(play)
    assert found(world) == Found(shares={letter: record})


def test_a_trade_that_the_user_made_a_sale_of_is_not_corrected() -> None:
    play, record, world = booked_live()
    edit(world, 1, side="sell")
    letter = play.won(9_000, 103, 10, 9_600)
    world.add(play)
    assert found(world) == Found(shares={letter: record})


def test_a_trade_that_is_right_already_is_left_alone() -> None:
    play, record, world = booked_live()
    edit(world, 1, qty=10, total=9_600, unit_price=960)
    letter = play.won(9_000, 103, 10, 9_600)
    world.add(play)
    assert found(world) == Found(shares={letter: record})


def test_trades_that_are_right_together_are_left_alone() -> None:
    play = Play()
    play.open(0)
    record = play.buy(100, 10, 9_590)
    play.buy(200, 5, 4_700)
    world = World(play)
    book(world)
    edit(world, 2, total=4_710, unit_price=942)
    letter = play.won(9_000, 260, 15, 14_300)  # one for both
    world.add(play)
    assert found(world) == Found(shares={letter: record})


def test_a_part_was_booked_from_its_letter_before_the_purchase_was_there() -> None:
    late = Play(1_000, db=TWO)
    part = late.won(2_000, 103, 320, 32_000, **FROM_ALLIANCE)
    world = World(late)
    book(world)
    early = Play()
    early.open(0)
    record = early.buy(100, 480, 48_000)
    world.add(early)
    entry = only(world)
    assert (entry.records, entry.changes) == ([record], [Correction(1, 160, 16_000)])
    book(world)
    assert world.held() == {(ALLIANCE, CLOTH): (480, 48_000)}
    rest = late.won(90_000, 103, 160, 16_000, **FROM_ALLIANCE)
    world.add(late)
    assert found(world) == Found(shares={rest: record})
    assert part in world.decisions


@pytest.mark.parametrize("edited", [False, True])
def test_the_copy_of_a_booked_letter_is_no_part_of_a_correction(edited: bool) -> None:
    """The second computer saw one letter of a purchase, the first one the purchase and both."""
    two = Play(40_000, db=TWO)
    booked = two.won(41_000, 103, 320, 32_000, **FROM_ALLIANCE)
    world = World(two)
    book(world)
    if edited:  # the difference stays the same
        edit(world, 1, total=32_500)
    play = Play()
    play.open(0)
    record = play.buy(100, 480, 48_000)
    copy = play.won(9_000, 103, 320, 32_000, **FROM_ALLIANCE)
    world.add(play)
    assert (only(world).records, only(world).changes) == ([record], [Correction(1, 160, 16_000)])
    assert found(world).shares == {copy: booked}
    rest = play.won(9_001, 103, 160, 16_100, **FROM_ALLIANCE)
    world.add(play)
    entry = only(world)
    assert (entry.key, entry.place[1]) == (f"correction:{record}", 5)
    assert (entry.records, entry.changes) == ([record, rest], [Correction(1, 160, 16_100)])
    assert found(world).shares == {copy: booked}


def test_of_several_trades_the_oldest_is_corrected() -> None:
    """Two letters were booked as purchases of their own, then the purchase came."""
    late = Play(1_000, db=TWO)
    first = late.won(2_000, 103, 320, 32_000, **FROM_ALLIANCE)
    world = World(late)
    book(world)
    for i in range(6):  # others were booked between the two
        late.won(2_000, 5_000 + 1_000 * i, 1, 100, **FROM_ALLIANCE)
    world.add(late)
    book(world)
    late.won(2_000, 104, 150, 15_000, **FROM_ALLIANCE)
    world.add(late)
    book(world)
    assert world.trades[8].qty == 150
    early = Play()
    early.open(0)
    record = early.buy(100, 480, 48_000)
    world.add(early)
    assert only(world).changes == [Correction(1, 10, 1_000)]
    # The user has made one of them the whole purchase, and forgot the other one.
    edit(world, 1, qty=480, total=48_000)
    assert found(world) == Found(shares={record: first})


def test_a_difference_that_is_more_than_the_oldest_trade_goes_on_to_the_next() -> None:
    """Bought for 150 and 200, says the window; the letters say 150 for all."""
    play = Play()
    play.open(0)
    play.buy(100, 1, 150)
    play.buy(200, 3, 200)
    world = World(play)
    book(world)
    letter = play.won(9_000, 260, 4, 150)
    world.add(play)
    entry = only(world)
    assert entry.records == [letter]
    assert entry.changes == [Correction(1, 0, -150), Correction(2, 0, -50)]
    book(world)
    assert world.held() == {(ALLIANCE, CLOTH): (4, 150)}


@pytest.mark.parametrize(
    ("edited", "total", "changes"),
    [
        # 14 for 1,400 is 10 for 1,000: the oldest trade goes. That the other one alone is right
        # says nothing as long as both are what was booked,
        (None, 600, [Correction(1, -4, -400)]),
        # also when the user has edited the first one, but neither its units nor its money.
        ((4, 400), 600, [Correction(1, -4, -400)]),
        # 10 for 990: and 10 copper of the other one
        (None, 590, [Correction(1, -4, -400), Correction(2, 0, -10)]),
        (None, 610, [Correction(1, -4, -400), Correction(2, 0, 10)]),
        # The user has made the oldest one 2 for 390: it lacks two of the four units too many.
        ((2, 390), 610, [Correction(1, -2, -390), Correction(2, -2, 0)]),
    ],
)
def test_a_trade_of_which_nothing_is_left_takes_its_money_along(
    edited: Purchase | None, total: int, changes: list[Correction]
) -> None:
    """Two purchases of 4 and of 10 units, until a letter between them shows that they were one."""
    late = Play(1_000, db=TWO)
    late.won(2_000, 700, 4, 400, **FROM_ALLIANCE)
    world = World(late)
    book(world)
    early = Play()
    early.open(0)
    early.buy(200, 10, 1_000)
    world.add(early)
    book(world)
    assert world.held() == {(ALLIANCE, CLOTH): (14, 1_400)}
    if edited:
        edit(world, 1, qty=edited[0], total=edited[1])
    late.won(2_001, 450, 6, total, **FROM_ALLIANCE)
    world.add(late)
    assert only(world).changes == changes


def test_a_late_letter_shows_that_what_was_booked_as_one_purchase_were_two() -> None:
    """Two purchases at home, three minutes apart, and an upload after the first. Its letter is
    taken at home, so the laptop sees that of the second alone, and its file comes first."""
    home = Play()
    home.open(0)
    home.buy(100, 2, 200)
    world = World(home)
    book(world)
    laptop = Play(5_000, db=TWO)
    laptop.won(5_010, 282, 4, 480, **FROM_ALLIANCE)
    world.add(laptop)
    assert only(world).changes == [Correction(1, 2, 280)]  # nothing says yet that it is another
    book(world)
    letter = home.won(150, 102, 2, 200, **FROM_ALLIANCE)
    second = home.buy(280, 4, 480)
    world.add(home)
    entry = only(world)
    assert (entry.key, entry.ts) == (f"correction:{second}", T0 + 102)
    assert (entry.records, entry.changes) == ([second, letter], [Correction(1, 2, 200)])
    book(world)
    assert world.held() == {(ALLIANCE, CLOTH): (6, 680)}
    assert found(world) == Found()


def test_a_booked_purchase_can_become_smaller_without_a_record_of_its_own() -> None:
    """The window did not show the purchase of 14. Its letter counts for the 2 that were bought
    after it, until the next ones come: the letters are too few now, and the 2 are 2 again. The
    trade is right as soon as their own letter is there."""
    play = Play()
    play.won(60, 30, 14, 1_470)
    play.open(200)
    play.buy(250, 2, 216)
    world = World(play)
    assert only(world).rows[0].qty == 14
    book(world)
    play.buy(550, 29, 2_998)
    world.add(play)
    assert [(p.kind, p.rows[0].qty) for p in found(world).proposals] == [("purchase", 29)]
    book(world)
    play.won(700, 252, 2, 216)
    play.won(700, 552, 29, 2_998)
    world.add(play)
    assert only(world).changes == [Correction(1, 2, 216)]
    book(world)
    assert world.held() == {(ALLIANCE, CLOTH): (14 + 2 + 29, 1_470 + 216 + 2_998)}


def test_a_purchase_that_rests_on_two_trades_with_others() -> None:
    """Twice a purchase was booked with the letter of another one. Both letters belong to a third
    purchase, as the file from home shows with the right letters of the two."""
    home, laptop = Play(), Play(5_000, db=TWO)
    home.open(0)
    home.buy(100, 2, 200)
    home.buy(590, 3, 300)
    world = World(home)
    book(world)
    laptop.won(5_010, 282, 4, 480, **FROM_ALLIANCE)
    laptop.won(5_010, 772, 5, 600, **FROM_ALLIANCE)
    world.add(laptop)
    book(world)
    assert [(t.qty, t.total) for t in world.trades.values()] == [(4, 480), (5, 600)]
    home.buy(500, 9, 1_080)
    home.won(800, 102, 2, 200, **FROM_ALLIANCE)
    home.won(800, 592, 3, 300, **FROM_ALLIANCE)
    world.add(home)
    assert only(world).changes == [Correction(1, 5, 500)]
    book(world)
    assert world.held() == {(ALLIANCE, CLOTH): (2 + 3 + 9, 200 + 300 + 1_080)}


def test_letters_of_a_part_lead_to_their_trades_too() -> None:
    """The laptop's letters were booked with the purchase of 2 and by itself. The file from home
    shows that they are 7 of 10 others."""
    home, laptop = Play(), Play(5_000, db=TWO)
    home.open(0)
    home.buy(100, 2, 200)
    world = World(home)
    book(world)
    laptop.won(5_010, 282, 3, 300, **FROM_ALLIANCE)
    laptop.won(5_010, 700, 4, 400, **FROM_ALLIANCE)
    world.add(laptop)
    book(world)
    assert [(t.qty, t.total) for t in world.trades.values()] == [(3, 300), (4, 400)]
    home.buy(500, 10, 1_000)
    home.won(800, 102, 2, 200, **FROM_ALLIANCE)
    world.add(home)
    assert only(world).changes == [Correction(1, 5, 500)]
    book(world)
    assert world.held() == {(ALLIANCE, CLOTH): (2 + 10, 200 + 1_000)}


def test_a_trade_of_the_user_can_stand_for_two_purchases() -> None:
    """Each letter changes it by its own difference, and the rest stays."""
    play = Play()
    play.open(0)
    first, second = play.buy(100, 10, 9_590), play.buy(200, 5, 4_700)
    world = World(play)
    book(world)
    world.apply(LedgerChange(delete={2}, ties=[(1, Tie(second))], decisions={second: "booked"}))
    edit(world, 1, qty=16, total=15_000)
    letters = [play.won(9_000, 103, 10, 9_600), play.won(9_000, 203, 5, 4_720)]
    world.add(play)
    entries = found(world).proposals
    assert [p.records for p in entries] == [[letter] for letter in letters]
    assert [p.changes for p in entries] == [[Correction(1, 0, 10)], [Correction(1, 0, 20)]]
    assert first in world.decisions


def test_a_difference_that_was_left_out_is_not_part_of_the_next_one() -> None:
    play, _, world = booked_live()
    letter = play.won(9_000, 240, 12, 11_000)
    world.add(play)
    assert only(world).changes == [Correction(1, 2, 1_410)]
    leave(world, letter)
    play.won(9_000, 300, 1, 95)
    world.add(play)
    assert only(world).changes == [Correction(1, 1, 95)]
    [closed] = found(world).closed
    assert (closed.proposal.records, closed.proposal.changes) == (
        [letter],
        [Correction(1, 2, 1_410)],
    )


def test_a_purchase_becomes_smaller_after_a_difference_was_left_out() -> None:
    """No record is new in it, so there is nothing that an entry could rest on."""
    play = Play()
    play.won(60, 30, 14, 1_470)
    play.open(200)
    play.buy(250, 2, 216)
    world = World(play)
    book(world)
    letter = play.won(300, 20, 1, 95)
    world.add(play)
    assert only(world).changes == [Correction(1, 1, 95)]
    leave(world, letter)
    play.buy(550, 29, 2_998)
    world.add(play)
    assert [(p.kind, p.rows[0].qty) for p in found(world).proposals] == [("purchase", 29)]
    assert [c.proposal.records for c in found(world).closed] == [[letter]]


def two_computers(seed: int) -> tuple[Purchase, Purchase]:
    """What a character has bought in an evening, and what the ledger holds of it. He changes
    between two computers. The mailbox shows the letters that nobody has taken yet. Now and then
    the file of one computer is uploaded, and everything on the page is booked."""
    rng, world, t = random.Random(seed), World(asks_house=False), 0
    files: dict[str, list[Play]] = {ONE: [], TWO: []}
    known: dict[str, dict[int, str]] = {ONE: {}, TWO: {}}  # the letters that each file has
    mail: dict[int, tuple[int, int, int]] = {}  # when it came, units, total
    units = total = letters = 0

    def upload(db: str) -> None:
        world.add(*files[db])
        source = world.source()
        opened = booking.review(source, interpret(source))
        world.apply(booking.book(opened, booking.defaults(opened.found)))

    def log_in(db: str) -> Play:
        files[db].append(Play(t, db=db, prev=files[db][-1] if files[db] else None))
        return files[db][-1]

    play = log_in(ONE)
    todo = rng.choices(["buy", "mailbox", "log in", "upload"], [4, 1, 1, 1], k=30)
    for what in (*todo, "mailbox"):
        t += rng.choice([5, 60, 170, 280])
        if what == "log in":
            play = log_in(rng.choice([ONE, TWO]))
        elif what == "upload":
            upload(play.db)
        elif what == "buy":
            parts = rng.sample(range(1, 30), rng.choice([1, 2]))
            prices = [n * rng.randint(90, 110) for n in parts]
            if rng.random() < 0.8:  # else the window did not show it
                play.open(t)
                play.buy(t, sum(parts), sum(prices))
                play.close(t + 2)
            units, total, t = units + sum(parts), total + sum(prices), t + 2
            for qty, price in zip(parts, prices, strict=True):
                letters += 1
                mail[letters] = t, qty, price
        else:
            for i, letter in mail.items():
                if i not in known[play.db]:
                    known[play.db][i] = play.won(t, *letter)
            for i in [i for i in mail if rng.random() < 0.7]:
                play.taken(t, known[play.db][i])
                del mail[i]
    upload(TWO)
    upload(ONE)
    return (units, total), world.held()[ALLIANCE, CLOTH]


def test_whenever_a_file_is_uploaded_the_ledger_ends_with_what_was_bought() -> None:
    for seed in range(150):
        bought, held = two_computers(seed)
        assert held == bought, seed


def test_two_letters_that_were_booked_alone_are_the_whole_purchase() -> None:
    late = Play(1_000, db=TWO)
    first = late.won(2_000, 103, 320, 32_000, **FROM_ALLIANCE)
    late.won(2_000, 104, 160, 16_000, **FROM_ALLIANCE)
    world = World(late)
    book(world)
    early = Play()
    early.open(0)
    record = early.buy(100, 480, 48_000)
    world.add(early)
    assert found(world) == Found(shares={record: first})
    assert world.held() == {(ALLIANCE, CLOTH): (480, 48_000)}


def test_units_of_a_trade_that_the_user_has_deleted_do_not_come_back() -> None:
    """Two letters were booked as purchases of their own. One trade is gone when the purchase
    comes to which both belong."""
    late = Play(1_000, db=TWO)
    first = late.won(2_000, 103, 320, 32_000, **FROM_ALLIANCE)
    late.won(2_000, 104, 160, 16_000, **FROM_ALLIANCE)
    world = World(late)
    book(world)
    world.apply(LedgerChange(delete={2}))
    early = Play()
    early.open(0)
    record = early.buy(100, 480, 48_000)
    world.add(early)
    assert found(world) == Found(shares={record: first})


def test_units_of_a_booked_purchase_that_no_letter_has_shown() -> None:
    _, _, world = booked_live()
    assert purchases(read(world.source(), ALDA)) == (Found(), [Unseen(ALDA, CLOTH, 10, T0 + 102)])


def test_a_purchase_that_was_left_can_be_put_back() -> None:
    play = Play()
    play.open(0)
    record = play.buy(100, 10, 9_590)
    world = World(play)
    entry = only(world)
    leave(world, record)
    assert found(world) == Found(closed=[Closed(entry, "left")])
    letter = play.won(9_000, 103, 10, 9_600)
    world.add(play)
    [closed] = found(world).closed
    assert (closed.proposal.key, closed.proposal.records) == (f"purchase:{record}", [record])
    assert found(world).shares == {letter: record}
    assert found(world).proposals == []


def test_a_purchase_whose_trade_was_deleted_is_not_proposed_again() -> None:
    _, record, world = booked_live()
    world.apply(LedgerChange(delete={1}))
    [closed] = found(world).closed
    assert (closed.state, closed.proposal.records) == ("deleted", [record])
    assert closed.proposal.rows[0].total == 9_590
    assert found(world).proposals == []


@pytest.mark.parametrize(("total", "difference"), [(9_600, 10), (9_590, 0)])
def test_a_correction_that_was_left_out_names_its_trade(total: int, difference: int) -> None:
    """Also when it would change nothing: an undo of the purchase opens its records again."""
    play, _, world = booked_live()
    letter = play.won(9_000, 103, 10, total)
    world.add(play)
    leave(world, letter)
    [closed] = found(world).closed
    entry = closed.proposal
    assert (closed.state, entry.kind, entry.key) == ("left", "correction", f"correction:{letter}")
    assert (entry.records, entry.changes) == ([letter], [Correction(1, 0, difference)])
    assert found(world).proposals == []


# --- fields and files that a client or a hand has broken ----------------------------------


def test_no_field_has_to_be_there() -> None:
    """But those without which the file reader skips a record."""
    needed = {"open": (), "bid": ("id", "amount"), "letter": ("seen", "left")}
    for kind, keep in needed.items():
        play = Play()
        play.open(0)
        play.buy(10, 10, 9_590)
        play.bid(20, 77, 12_000, 12_000)
        play.won(9_000, 13, 10, 9_600, **FROM_ALLIANCE)
        play.won(9_000, 5_000, 1, 5_000, BAG)
        fields = {name for r in play.records if r["k"] == kind for name in r}
        for name in fields - {"n", "s", "t", "k", *keep}:
            kept = [{**r} for r in play.records]
            for r in kept:
                if r["k"] == kind:
                    r.pop(name, None)
            broken = Play()
            broken.records, broken.n = kept, play.n
            assert found(World(broken)).proposals, name


def test_at_most_fifty_orders_wait_for_an_answer() -> None:
    play = Play()
    play.open(0)
    first = play.add(1, "buy", item=CLOTH, qty=1)
    for i in range(1, 52):
        play.add(2, "quote", unit=1, total=i)
        play.add(2, "buy_yes", item=CLOTH, qty=i)
        if i < 51:
            play.add(3, "buy", item=CLOTH, qty=i + 1)
    for _ in range(51):
        play.add(4, "buy_ok")
    assert sorted(bought(play)) == [(i, i) for i in range(2, 52)]
    assert [n.key for n in notes(play)] == [f"purchase:{first}"]


def quick(play: Play, limit: float = 10) -> Found:
    """The records go in piece by piece: a part of the file holds no more than 2 MB."""
    world, records = World(), play.records
    for i in range(0, len(records), 5_000):
        play.records = records[i : i + 5_000]
        world.add(play)
    reading = read(world.source(), ALDA)
    began = time.perf_counter()
    out, _ = purchases(reading)
    assert time.perf_counter() - began < limit
    return out


def test_many_purchases_and_letters_of_one_minute() -> None:
    play = Play()
    play.open(0)
    for i in range(5_000):
        play.buy(i % 58, 3 + i % 5, 1_000)
    for i in range(5_000):
        play.won(9_000, i % 60, 2 + i % 3, 700)
    assert len(quick(play).proposals) > 1_000


def test_a_long_chain_of_purchases_without_letters() -> None:
    play = Play()
    play.open(0)
    for i in range(12_000):
        play.buy(5 * i, 10, 9_590)
    assert len(quick(play).proposals) == 12_000


def test_many_orders_without_an_answer() -> None:
    play = Play()
    for i in range(20_000):
        play.add(i // 1_000, "buy", item=CLOTH, qty=10)
        play.add(i // 1_000, "buy_yes", item=CLOTH, qty=10)
    assert len(quick(play).notes) == 20_000
