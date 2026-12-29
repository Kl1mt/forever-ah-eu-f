"""P18: trades logged by hand that may be what the addon recorded (spec 13 section 3.9)."""

from __future__ import annotations

import random
import time
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from itertools import count
from typing import Any

import pytest

from fah.addon.hand import match
from fah.addon.model import (
    BLACKWATER,
    DAY,
    GUESS,
    HORDE,
    Correction,
    Hand,
    Kind,
    Link,
    Proposal,
    Question,
    Row,
)
from fah.ledger.core import Trade
from tests.addon.records import (
    ALDA,
    BAG,
    BERT,
    CLOTH,
    HOUR,
    LEATHER,
    ORK,
    STEW,
    T0,
    World,
    entry,
    trade,
)

HOME = 111
SIDE: dict[Kind, str] = {
    "purchase": "buy",
    "sale": "sell",
    "merchant": "vendor_sell",
    "lost": "deposit_lost",
}
NUMBER = count(1)  # of the records of these entries

Answer = tuple[tuple[int, ...], str | None] | None


def one(
    kind: Kind,
    t: int,
    qty: int,
    total: int,
    *,
    house: int | None = HOME,
    sku: int | None = CLOTH,
    cut: int = 0,
    seen: int = 0,
    choices: tuple[int, ...] = (),
    **fields: Any,
) -> Proposal:
    """An entry with one row; without a house or a sku it asks for it. `seen` as `t`."""
    guid = fields.get("guid", ALDA)
    home = HORDE if guid == ORK else HOME
    asked = []
    if house is None and kind != "merchant":
        asked.append(Question("house:a", "house", (home, BLACKWATER), None))
    if sku is None:
        asked.append(Question("sku:a", "sku", choices, None))
    row = Row(T0 + t, house, sku, SIDE[kind], qty, total, cut)
    first_seen = T0 + seen if seen else 0
    return entry(kind, next(NUMBER), row, seen=first_seen, questions=asked, **fields)


def bought(t: int, qty: int, total: int, **fields: Any) -> Proposal:
    return one("purchase", t, qty, total, **fields)


def sold(t: int, qty: int, total: int, *, seen: int, **fields: Any) -> Proposal:
    return one("sale", t, qty, total, seen=seen, **fields)


def made(t: int, bags: int, *, house: int = HOME, sku: int = BAG, **fields: Any) -> Proposal:
    n = next(NUMBER)
    rows = [
        Row(T0 + t, house, CLOTH, "craft_in", 4 * bags, 0, craft=f"craft:{n}"),
        Row(T0 + t, house, sku, "craft_out", bags, 0, craft=f"craft:{n}"),
    ]
    return entry("craft", n, *rows, crafts=bags, **fields)


def matched(entries: Sequence[Proposal], trades: Iterable[Trade]) -> list[Proposal]:
    return match(World(trades=trades).source(), entries)


def hands(entries: Sequence[Proposal], *trades: Trade) -> list[Answer]:
    """The trades and the answer of every entry; one that was joined with an earlier one says so."""
    after = {p.key: p for p in matched(entries, trades)}
    out: list[Answer] = []
    for p in entries:
        hand = after[p.key].hand if p.key in after else Hand((), "take")
        out.append((hand.trades, hand.answer) if hand else None)
    return out


JOINED: Answer = ((), "take")


# --- what may be the same trade -----------------------------------------------------------


def test_ten_were_planned_and_seven_and_three_bought() -> None:
    first, second = bought(0, 7, 6_650), bought(600, 3, 2_940)
    (p,) = matched([first, second], [trade(1, 1_200, "buy", 10, 10_000, opp_id=5)])
    assert p.hand == Hand((1,), "take")
    assert (sum(r.qty for r in p.rows), sum(r.total for r in p.rows)) == (10, 9_590)
    assert (p.key, p.ts, p.place) == (first.key, first.ts, first.place)
    assert (p.records, p.ticked) == ([*first.records, *second.records], True)


@pytest.mark.parametrize(
    ("fields", "same"),
    [
        ({}, True),
        ({"side": "sell"}, False),
        ({"sku": LEATHER}, False),
        ({"house": 117}, False),
        ({"t": -DAY}, True),
        ({"t": -DAY - 1}, False),
        ({"t": DAY}, True),
        ({"t": DAY + 1}, False),
    ],
    ids=str,
)
def test_side_item_house_and_time_have_to_be_the_same(fields: dict[str, Any], same: bool) -> None:
    given: dict[str, Any] = {"t": 60, "side": "buy", "qty": 10, "total": 9_000} | fields
    expected = ((1,), "take") if same else None
    assert hands([bought(0, 10, 9_000)], trade(1, **given)) == [expected]


@pytest.mark.parametrize(
    ("at", "same"),
    [
        pytest.param(-DAY - 1, False, id="more than 24 hours before it came"),
        pytest.param(-DAY, True, id="24 hours before it came"),
        pytest.param(2 * DAY, True, id="between"),
        pytest.param(6 * DAY, True, id="24 hours after it was seen"),
        pytest.param(6 * DAY + 1, False, id="more than 24 hours after it was seen"),
    ],
)
def test_the_24_hours_after_a_letter_count_from_the_moment_it_was_seen(at: int, same: bool) -> None:
    p = sold(0, 10, 9_000, seen=5 * DAY)
    assert hands([p], trade(1, at, "sell", 10, 9_000)) == [((1,), "take") if same else None]


@pytest.mark.parametrize(
    ("since", "at", "same"),
    [
        (None, -DAY - 1, False),  # its auction is not known
        (-3 * DAY, -3 * DAY, True),
        (-3 * DAY, -3 * DAY - 1, False),
        (-HOUR, -DAY, True),
    ],
)
def test_a_sale_can_be_logged_as_soon_as_its_auction_is_up(
    since: int | None, at: int, same: bool
) -> None:
    """When the game told of it. Its letter is written later, when the mailbox is opened [A13]."""
    p = sold(0, 10, 9_000, seen=5 * DAY, since=None if since is None else T0 + since)
    expected = ((1,), "take") if same else None
    assert hands([p], trade(1, at, "sell", 10, 9_000)) == [expected]


@pytest.mark.parametrize("house", [HOME, BLACKWATER, HORDE])
@pytest.mark.parametrize("kind", ["purchase", "sale", "lost", "merchant"])
def test_an_entry_without_a_house_can_be_a_trade_on_its_home_house_or_on_blackwater(
    kind: Kind, house: int
) -> None:
    p = one(kind, 0, 10, 9_000, house=None)
    (q,) = matched([p], [trade(1, 60, SIDE[kind], 10, 9_000, house=house)])
    assert q.hand == (None if house == HORDE else Hand((1,), "take"))
    assert q.questions == p.questions  # with `both` the user has to answer them
    assert q.ticked == (house != HORDE or kind == "merchant")


def test_a_horde_character_has_another_home_house() -> None:
    p = bought(0, 10, 9_000, house=None, guid=ORK)
    trades = [trade(i, 60, "buy", 10, 9_000, house=h) for i, h in ((1, HOME), (2, HORDE))]
    assert hands([p], *trades) == [((2,), "take")]


@pytest.mark.parametrize(("sku", "same"), [(CLOTH, True), (STEW, True), (LEATHER, False)])
def test_an_entry_that_asks_for_its_item_can_be_a_trade_with_one_of_the_choices(
    sku: int, same: bool
) -> None:
    p = sold(0, 1, 9_000, seen=60, sku=None, choices=(CLOTH, STEW))
    expected = ((1,), "take") if same else None
    assert hands([p], trade(1, 60, "sell", 1, 8_000, sku=sku)) == [expected]


def test_an_item_to_be_searched_for_names_trades_with_the_same_units_and_money() -> None:
    p = sold(0, 1, 9_000, seen=60, sku=None)
    same = [trade(i, 60 * i, "sell", 1, 9_000, sku=s) for i, s in ((1, LEATHER), (2, STEW))]
    others = [
        trade(3, 60, "sell", 1, 8_999, sku=STEW),
        trade(4, 60, "sell", 2, 9_000, sku=STEW),
        trade(5, 60, "buy", 1, 9_000, sku=STEW),
        trade(6, 60, "sell", 1, 9_000, sku=STEW, house=117),
        trade(7, 2 * DAY, "sell", 1, 9_000, sku=STEW),
    ]
    assert hands([p], *same, *others) == [((1, 2), None)]


def test_an_item_to_be_searched_for_comes_after_all_that_are_known() -> None:
    unknown = sold(0, 10, 9_000, seen=60, sku=None)
    known = [sold(1, 4, 3_600, seen=60, sku=STEW), sold(2, 6, 5_400, seen=60, sku=STEW)]
    trades = [trade(1, 60, "sell", 10, 9_000, sku=STEW)]
    assert hands([unknown, *known], *trades) == [None, ((1,), "take"), JOINED]
    # Two of them are not joined: nobody knows that they are the same item.
    pair = [sold(i, 5, 4_500, seen=60, sku=None) for i in (0, 1)]
    assert hands(pair, *trades) == [None, None]


def test_what_a_trade_logged_by_hand_is() -> None:
    entries = [bought(0, 10, 9_000), sold(1, 10, 9_000, seen=60), one("lost", 2, 10, 90)]
    world = World(
        trades=[
            trade(1, 0, "buy", 10, 9_000),
            trade(2, 0, "sell", 10, 9_000, source=GUESS),
            trade(3, 0, "deposit_lost", 10, 90, source="csv"),
        ]
    )
    world.links = [Link(1, "gone", None, None, 1, datetime.now(UTC), None)]
    # one with a link, a guess of the import, a row of a CSV file
    found = [p.hand for p in match(world.source(), entries)]
    assert found == [None, None, Hand((3,), "take")]


def test_a_correction_has_no_trade_logged_by_hand() -> None:
    p = replace(bought(0, 10, 9_000), kind="correction", rows=[], changes=[Correction(9, 1, 1)])
    assert hands([p], trade(1, 0, "buy", 10, 9_000)) == [None]


def test_nothing_that_was_given_is_changed() -> None:
    entries = [bought(0, 7, 6_650), bought(600, 3, 2_940)]
    before = [replace(p) for p in entries]
    matched(entries, [trade(1, 1_200, "buy", 10, 10_000)])
    assert entries == before


# --- one trade and one entry --------------------------------------------------------------


def test_a_trade_is_used_once_and_by_the_nearest() -> None:
    entries = [bought(t, 10, 9_000) for t in (0, 1_000, 2_000)]
    assert hands(entries, trade(1, 1_100, "buy", 10, 9_000)) == [None, ((1,), "take"), None]


def test_equal_money_goes_before_the_nearest() -> None:
    entries = [bought(0, 10, 9_000), bought(1_000, 10, 8_000)]
    trades = [trade(1, 1_000, "buy", 10, 9_000), trade(2, 9_000, "buy", 10, 7_000)]
    assert hands(entries, *trades) == [((1,), "take"), ((2,), "take")]


def test_the_cut_of_a_sale_is_money_too() -> None:
    entries = [sold(t, 10, 9_000, seen=100, cut=cut) for t, cut in ((0, 450), (1, 900))]
    trades = [trade(i, 100, "sell", 10, 9_000, cut=cut) for i, cut in ((1, 900), (2, 450))]
    assert hands(entries, *trades) == [((2,), "take"), ((1,), "take")]


def test_the_purchase_of_yesterday_and_the_one_of_today_keep_their_trades() -> None:
    entries = [bought(0, 10, 9_590), bought(DAY + 3_000, 10, 9_590)]
    trades = [trade(1, 60, "buy", 10, 9_590), trade(2, DAY + 3_180, "buy", 10, 9_590)]
    assert hands(entries, *trades) == [((1,), "take"), ((2,), "take")]


@pytest.mark.parametrize("when", ["came", "read"])
def test_equal_letters_that_were_read_together_find_their_own_trades(when: str) -> None:
    """Equal sales of five days that were all read on the sixth. Their trades have the time of the
    sale (a CSV file, or a former import whose records were deleted) or that of the reading."""
    entries = [sold(i * HOUR, 20, 4_000, seen=5 * DAY) for i in range(120)]
    trades = [
        trade(120 - i, i * HOUR if when == "came" else 5 * DAY + i, "sell", 20, 4_000)
        for i in range(120)
    ]
    found = hands(entries, *trades)
    assert sorted(h[0] for h in found if h) == [(i,) for i in range(1, 121)]
    if when == "came":
        assert found == [((120 - i,), "take") for i in range(120)]


@pytest.mark.parametrize("money", ["as recorded", "rounded"])
def test_a_hundred_equal_lots_that_were_logged_when_all_were_bought(money: str) -> None:
    entries = [bought(60 * i, 20, 18_000 + i) for i in range(100)]
    trades = [
        trade(i, 6_000 + i, "buy", 20, 18_000 + (i if money == "as recorded" else 0))
        for i in range(100)
    ]
    found = hands(entries, *trades)
    assert sorted(h[0] for h in found if h and h[1]) == [(i,) for i in range(100)]
    if money == "as recorded":
        assert found == [((i,), "take") for i in range(100)]


def test_of_two_that_are_equally_near_the_one_without_a_question_takes_the_trade() -> None:
    asks, knows = (sold(t, 1, 9_000, seen=60, house=h) for t, h in ((0, None), (1, HOME)))
    # The other way round nobody would ask on which house the first one was sold.
    assert hands([asks, knows], trade(1, 60, "sell", 1, 9_000)) == [None, ((1,), "take")]


# --- one trade and several entries --------------------------------------------------------


def test_the_letters_of_one_sale_are_one_entry_at_the_time_of_the_last() -> None:
    entries = [
        sold(0, 4, 400, seen=900, evidence=["a"], shown=None),
        sold(300, 5, 500, seen=950, evidence=[], shown=None),
        sold(600, 1, 100, seen=900, evidence=["b"], shown=None),
    ]
    (p,) = matched(entries, [trade(1, 960, "sell", 10, 1_000)])
    assert (p.key, p.place, p.ts) == (entries[0].key, entries[0].place, T0 + 600)
    assert (p.seen, p.evidence, p.shown) == (T0 + 950, ["a", "b"], None)
    assert [r.qty for r in p.rows] == [4, 5, 1]


def test_a_purchase_that_is_joined_says_what_letters_have_shown_of_it() -> None:
    entries = [bought(0, 7, 700, shown=4), bought(10, 3, 300)]
    (p,) = matched(entries, [trade(1, 60, "buy", 10, 1_000)])
    assert p.shown == 7  # 4 of the first, all 3 of the second


def test_a_question_about_the_same_thing_is_asked_once() -> None:
    entries = [
        bought(0, 7, 700, house=None),
        bought(10, 3, 300, house=None, sku=None, choices=(CLOTH, STEW)),
    ]
    (p,) = matched(entries, [trade(1, 60, "buy", 10, 1_000)])
    assert p.questions == [entries[0].questions[0], entries[1].questions[1]]


def test_a_single_entry_goes_before_several() -> None:
    entries = [bought(0, 7, 700), bought(10, 3, 300), bought(20, 10, 5_000)]
    assert hands(entries, trade(1, 15, "buy", 10, 1_000)) == [None, None, ((1,), "take")]


@pytest.mark.parametrize(
    ("entries", "money", "expected"),
    [
        pytest.param(
            [(ALDA, 4, 400), (ALDA, 5, 900), (ALDA, 6, 600)],
            1_000,
            [((1,), "take"), None, JOINED],
            id="one price, whatever stands between them",
        ),
        pytest.param(
            [(ALDA, 4, 600), (ALDA, 5, 900), (ALDA, 6, 900)],
            1_000,
            [((1,), "take"), None, JOINED],
            id="one price that is not that of the trade",
        ),
        pytest.param(
            [(ALDA, 4, 400), (ALDA, 6, 900), (ALDA, 5, 500)],
            1_300,
            [((1,), "take"), JOINED, None],
            id="one character, when no price fits",
        ),
        pytest.param(
            [(ALDA, 4, 400), (BERT, 5, 500), (ALDA, 6, 600)],
            1_000,
            [((1,), "take"), None, JOINED],
            id="one character, whatever another one bought between",
        ),
        pytest.param(
            [(ALDA, 4, 400), (BERT, 6, 600), (ALDA, 2, 200)],
            1_000,
            [((1,), None), ((1,), None), ((1,), None)],
            id="two characters: nobody knows, so all of them ask",
        ),
        pytest.param(
            [(ALDA, 4, 400), (ALDA, 6, 600), (ALDA, 4, 300), (ALDA, 6, 450)],
            1_000,
            [((1,), "take"), JOINED, None, None],
            id="equal money before the nearest",
        ),
        pytest.param(
            [(ALDA, 4, 400), (ALDA, 6, 600), (ALDA, 4, 400), (ALDA, 6, 600)],
            1_000,
            [None, None, ((1,), "take"), JOINED],
            id="the nearest",
        ),
        pytest.param(
            [(ALDA, 3, 300), (ALDA, 4, 400), (ALDA, 6, 600)],
            1_000,
            [None, ((1,), "take"), JOINED],
            id="not from the first one on",
        ),
        pytest.param(
            [(ALDA, 4, 400), (ALDA, 5, 500), (ALDA, 6, 600)],
            1_000,
            [((1,), None), ((1,), None), ((1,), None)],
            id="4 and 6 do not follow each other",
        ),
    ],
)
def test_which_entries_are_one_trade_together(
    entries: list[tuple[str, int, int]], money: int, expected: list[Answer]
) -> None:
    given = [bought(60 * i, n, gold, guid=g) for i, (g, n, gold) in enumerate(entries)]
    assert hands(given, trade(1, 300, "buy", 10, money)) == expected


def test_a_series_belongs_to_the_trade_that_was_logged_after_its_last_part() -> None:
    # The second series has begun when the first one is logged, and is nearer than its end.
    entries = [bought(t, n, 10 * n) for t, n in ((0, 27), (9, 173), (51, 89), (60, 110), (83, 1))]
    trades = [trade(1, 33, "buy", 200, 5_200), trade(2, 117, "buy", 200, 5_200)]
    assert hands(entries, *trades) == [((1,), "take"), JOINED, ((2,), "take"), JOINED, JOINED]


def test_a_trade_finds_its_parts_however_much_was_bought_before_and_after_them() -> None:
    parts = [bought(0, 7, 6_650), bought(60, 3, 2_940)]
    before = [bought(t, 11, 9_900) for t in range(-600, 0)]
    after = [bought(t, 11, 9_900) for t in range(200, 800)]
    found = hands([*before, *parts, *after], trade(1, 120, "buy", 10, 10_000))
    assert [h for h in found if h] == [((1,), "take"), JOINED]


@pytest.mark.parametrize(("early", "late"), [(2, 1), (1, 8)], ids=["by time", "then by number"])
def test_of_two_trades_that_a_series_can_be_the_earlier_one_takes_it(early: int, late: int) -> None:
    trades = [trade(late, 600, "buy", 10, 1_000), trade(early, 300, "buy", 10, 1_000)]
    if early < late:
        trades[0] = trade(late, 300, "buy", 10, 1_000)
    assert hands([bought(0, 4, 400), bought(60, 6, 600)], *trades) == [((early,), "take"), JOINED]


def test_sales_to_a_merchant_and_lost_deposits_are_not_joined() -> None:
    for kind in ("merchant", "lost"):
        entries = [one(kind, t, 5, 50, house=HOME) for t in (0, 60)]
        both = ((1,), None)
        assert hands(entries, trade(1, 60, SIDE[kind], 10, 100)) == [both, both]


# --- several trades and one letter --------------------------------------------------------


@pytest.mark.parametrize(
    ("trades", "expected"),
    [
        pytest.param([(0, 111, 8, 800), (60, 111, 12, 1_200)], ((1, 2), "take"), id="8 and 12"),
        pytest.param(
            [(0, 111, 8, 800), (60, 111, 5, 900), (90, 111, 12, 1_200)],
            ((1, 3), "take"),
            id="one price first",
        ),
        pytest.param(
            [(0, 111, 8, 900), (60, 111, 12, 1_100)], ((1, 2), "take"), id="then any price"
        ),
        pytest.param([(0, 111, 8, 800), (60, 117, 12, 1_200)], ((2, 1), None), id="two houses"),
        pytest.param(
            [(0, 111, 8, 400), (30, 111, 12, 600), (60, 111, 8, 800), (90, 111, 12, 1_200)],
            ((3, 4), "take"),
            id="equal money first",
        ),
        pytest.param(
            [(0, 111, 8, 800), (30, 111, 12, 1_200), (3_000, 111, 8, 800), (3_600, 111, 12, 1_200)],
            ((3, 4), "take"),
            id="then the nearest to the moment it was read",
        ),
    ],
)
def test_trades_that_add_up_to_one_letter(
    trades: list[tuple[int, int, int, int]], expected: Answer
) -> None:
    letter = sold(-9 * HOUR, 20, 2_000, seen=HOUR, house=None)
    given = [
        trade(i, t, "sell", n, gold, house=h) for i, (t, h, n, gold) in enumerate(trades, start=1)
    ]
    assert hands([letter], *given) == [expected]


def test_trades_are_added_up_in_the_order_of_time() -> None:
    # These four are the numbers 6 to 9 of the shelf, which a set does not give back in order.
    old = [trade(i, -3 * DAY + i, "sell", 1, 100) for i in range(6)]
    new = [trade(6 + i, i * HOUR, "sell", n, 100 * n) for i, n in enumerate((9, 6, 4, 8))]
    assert hands([sold(0, 10, 1_000, seen=DAY)], *old, *new) == [((7, 8), "take")]


def test_one_trade_for_several_letters_goes_before_several_trades_for_one() -> None:
    letters = [sold(60 * i, n, 100 * n, seen=600) for i, n in enumerate((4, 6, 13))]
    trades = [trade(1, 660, "sell", 10, 1_000), trade(2, 661, "sell", 3, 300)]
    assert hands(letters, *trades) == [((1,), "take"), JOINED, ((2,), None)]


def test_trades_are_not_added_up_for_a_purchase_that_was_seen_live() -> None:
    trades = [trade(1, 60, "buy", 8, 800), trade(2, 90, "buy", 12, 1_200)]
    assert hands([bought(0, 20, 2_000)], *trades) == [((1, 2), None)]
    assert hands([bought(0, 20, 2_000, seen=60)], *trades) == [((1, 2), "take")]


# --- the units do not fit -----------------------------------------------------------------


def test_twelve_logged_and_ten_bought_ask() -> None:
    (p,) = matched([bought(0, 10, 9_000)], [trade(1, 60, "buy", 12, 11_000)])
    assert (p.hand, p.ticked) == (Hand((1,), None), False)


def test_every_entry_names_every_trade_it_may_be_the_same_price_first_then_the_nearest() -> None:
    entries = [bought(0, 10, 9_000), bought(500, 20, 20_000), bought(DAY + 400, 10, 9_000)]
    trades = [
        trade(1, 100, "buy", 12, 11_000),
        trade(2, 300, "buy", 11, 9_900),  # 900 each
        trade(3, 600, "buy", 13, 13_000),  # 1,000 each
        trade(4, 900, "buy", 14, 12_600),  # 900 each
    ]
    assert hands(entries, *trades) == [
        ((2, 4, 1, 3), None),
        ((3, 2, 1, 4), None),
        ((4, 3), None),  # the others lie more than 24 hours before it
    ]


def test_a_price_is_the_same_too_when_it_is_no_whole_number() -> None:
    trades = [trade(1, 60, "buy", 7, 10), trade(2, 600, "buy", 6, 20)]
    assert hands([bought(0, 3, 10)], *trades) == [((2, 1), None)]  # 10 for 3 and 20 for 6


def test_a_trade_that_another_entry_takes_is_not_named() -> None:
    entries = [bought(0, 10, 9_000), bought(60, 11, 9_900)]
    trades = [trade(1, 0, "buy", 10, 9_000), trade(2, 60, "buy", 12, 11_000)]
    assert hands(entries, *trades) == [((1,), "take"), ((2,), None)]


# --- crafts -------------------------------------------------------------------------------


def test_ten_bags_logged_once_are_the_entries_of_four_three_and_three() -> None:
    entries = [made(0, 4), made(600, 3), made(1_200, 3)]
    (p,) = matched(entries, [trade(1, 1_300, "craft_out", 10, 0, sku=BAG)])
    assert (p.hand, p.ticked) == (Hand((1,), "mine"), True)
    assert (p.key, p.ts, p.crafts) == (entries[0].key, entries[0].ts, 10)
    # With `both` they are three crafts again.
    assert len({r.craft for r in p.rows}) == 3
    assert p.records == [r for e in entries for r in e.records]


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({}, ((1,), "mine")),
        ({"qty": 5}, ((1,), None)),
        ({"sku": STEW}, None),
        ({"house": 117}, None),
        ({"t": DAY}, ((1,), "mine")),
        ({"t": DAY + 1}, None),
        ({"t": -DAY}, ((1,), "mine")),
        ({"t": -DAY - 1}, None),
        ({"side": "buy"}, None),
    ],
    ids=str,
)
def test_a_craft_logged_by_hand(fields: dict[str, Any], expected: Answer) -> None:
    given: dict[str, Any] = {"t": 60, "side": "craft_out", "qty": 4, "total": 0, "sku": BAG}
    given |= fields
    assert hands([made(0, 4)], trade(1, **given)) == [expected]


def test_of_crafts_that_add_up_the_nearest_are_taken_then_the_fewest() -> None:
    entries = [made(0, 4), made(100, 2), made(200, 2), made(300, 4)]
    late = trade(1, 310, "craft_out", 4, 0, sku=BAG)
    early = trade(2, 210, "craft_out", 4, 0, sku=BAG)
    assert hands(entries, late) == [None, None, None, ((1,), "mine")]
    assert hands(entries, early) == [None, ((2,), "mine"), JOINED, None]
    entries = [made(0, 2), made(0, 2), made(0, 4)]
    assert hands(entries, late) == [None, None, ((1,), "mine")]


def test_crafts_of_another_product_or_house_may_stand_between_those_that_add_up() -> None:
    entries = [made(0, 4), made(60, 1, sku=STEW), made(90, 2, house=HORDE), made(120, 3)]
    found = hands(entries, trade(1, 600, "craft_out", 7, 0, sku=BAG))
    assert found == [((1,), "mine"), None, None, JOINED]


def test_a_hundred_equal_crafts_that_were_logged_when_all_were_done() -> None:
    entries = [made(60 * i, 1) for i in range(100)]
    trades = [trade(i, 6_000 + i, "craft_out", 1, 0, sku=BAG) for i in range(100)]
    found = hands(entries, *trades)
    assert sorted(h[0] for h in found if h and h[1]) == [(i,) for i in range(100)]


def test_crafts_that_do_not_fit_ask_all_of_them() -> None:
    entries = [made(0, 4), made(600, 3), made(1_200, 3)]
    trades = [
        trade(1, 1_300, "craft_out", 9, 0, sku=BAG),
        trade(2, 100, "craft_out", 8, 0, sku=BAG),
    ]
    assert hands(entries, *trades) == [((2, 1), None), ((2, 1), None), ((1, 2), None)]


# --- all of it, against the rule read word by word ----------------------------------------


def may_be(p: Proposal, t: Trade) -> bool:
    """The first paragraph of 3.9, for one entry before it was joined."""
    row = p.rows[-1]
    at = int(t.ts.timestamp())
    houses = (p.home, BLACKWATER) if row.house is None else (row.house,)
    skus = next((q.choices for q in p.questions if q.what == "sku"), ())
    if row.sku is not None:
        item = t.sku_id == row.sku
    else:
        item = t.sku_id in skus if skus else (t.qty, t.total) == (row.qty, row.total)
    in_time = p.ts - DAY <= at <= max(p.ts, p.seen) + DAY
    return t.side == row.side and item and t.house_id in houses and in_time


def some_entry(rng: random.Random, kind: Kind) -> Proposal:
    t, qty = rng.randrange(40) * HOUR, rng.randint(1, 5)
    guid = rng.choice([ALDA, ALDA, ALDA, BERT])
    if kind == "craft":
        return made(t, qty, guid=guid)
    house = None if kind == "merchant" else rng.choice([HOME] * 6 + [BLACKWATER, None])
    sku, choices = rng.choice([(CLOTH, ())] * 6 + [(None, (CLOTH, STEW)), (None, ())])
    letter = kind in ("sale", "lost") or (kind == "purchase" and rng.random() < 0.4)
    seen = t + rng.randrange(40) * HOUR + 1 if letter else 0
    gold = qty * rng.choice([100, 100, 200])
    return one(kind, t, qty, gold, house=house, sku=sku, choices=choices, seen=seen, guid=guid)


def some_trades(rng: random.Random, entries: Sequence[Proposal]) -> list[Trade]:
    """Entries, sums of neighbours and parts of one, logged some hours later, and pure chance."""
    out: list[Trade] = []

    def log(side: str, at: int, qty: int, total: int) -> None:
        house, sku = rng.choice([HOME] * 8 + [BLACKWATER]), rng.choice([CLOTH] * 8 + [STEW])
        t = at - T0 + rng.choice([0, 1, 1, 2, 9, 30]) * HOUR
        sku = BAG if side == "craft_out" else sku
        out.append(trade(len(out) + 1, t, side, qty, total, house=house, sku=sku))

    for _ in range(rng.randint(1, 5)):
        i = rng.randrange(len(entries))
        rows = [p.rows[-1] for p in entries[i : i + rng.randint(1, 3)]]
        qty, total = sum(r.qty for r in rows), sum(r.total for r in rows)
        at = max(rows[-1].ts, entries[i].seen)
        first = rng.randint(1, qty) if rng.random() < 0.4 else qty
        log(rows[0].side, at, first, total * first // qty)
        if first < qty:
            log(rows[0].side, at, qty - first, total - total * first // qty)
        if rng.random() < 0.3:
            log(rows[0].side, at, rng.randint(1, 9), rng.randint(1, 9) * 100)
    return out


def check(p: Proposal, parts: Sequence[Proposal], named: Sequence[Trade], left: set[int]) -> None:
    """What holds for an entry that was made of these. `left`: trades it may be that no other
    entry has taken."""
    assert all(may_be(part, t) for part in parts for t in named)
    if p.hand is None or p.hand.answer is None:
        # Asked, or booked as it is: then it names every trade that the user must know of, and
        # none of them has its units, unless the item is to be searched for.
        assert {t.trade_id for t in named} == left
        assert len(parts) == 1
        searched = any(q.what == "sku" and not q.choices for q in p.questions)
        assert searched or all(t.qty != p.rows[-1].qty for t in named)
        return
    assert p.hand.answer == ("mine" if p.kind == "craft" else "take")
    assert sum(part.rows[-1].qty for part in parts) == sum(t.qty for t in named)
    if len(parts) > 1:
        assert p.kind in ("purchase", "sale", "craft")
        assert p.kind == "craft" or len({part.guid for part in parts}) == 1
    if len(named) > 1:
        assert p.seen and len({(t.house_id, t.sku_id) for t in named}) == 1


KINDS: list[Kind] = ["purchase", "sale", "merchant", "lost", "craft"]


def some_world(seed: int) -> tuple[list[Proposal], dict[int, Trade]]:
    """Entries of one kind, and the trades by their ids."""
    rng = random.Random(seed)
    kind = rng.choice(KINDS)
    entries = [some_entry(rng, kind) for _ in range(rng.randint(1, 9))]
    entries.sort(key=lambda p: (p.ts, p.place))
    return entries, {t.trade_id: t for t in some_trades(rng, entries)}


def test_nothing_is_named_that_does_not_fit_and_nothing_that_fits_is_forgotten() -> None:
    reached = Counter[tuple[Kind, str, str | None]]()
    for seed in range(1_500):
        entries, trades = some_world(seed)
        found = matched(entries, trades.values())
        given = {p.records[0]: p for p in entries}
        assert sorted(r for p in found for r in p.records) == sorted(given)
        used = [i for p in found if p.hand and p.hand.answer for i in p.hand.trades]
        assert len(used) == len(set(used))
        for p in found:
            parts, named = [given[r] for r in p.records], p.hand.trades if p.hand else ()
            left = {i for i, t in trades.items() if i not in used and may_be(p, t)}
            check(p, parts, [trades[i] for i in named], left)
            how = "joined" if len(parts) > 1 else "several" if len(named) > 1 else "one"
            answer = p.hand.answer if p.hand else None
            reached[p.kind, how if named else "none", answer] += 1
    # The worlds above are worth something: every way out is taken often.
    ways: list[tuple[Kind, str, str | None]] = [
        ("craft", "one", "mine"),
        ("craft", "joined", "mine"),
    ]
    ways += [(kind, "one", "take") for kind in KINDS if kind != "craft"]
    ways += [(kind, how, "take") for kind in KINDS[:2] for how in ("joined", "several")]
    ways += [(kind, how, None) for kind in KINDS for how in ("none", "one", "several")]
    assert {way: n for way in ways if (n := reached[way]) < 10} == {}


# --- more than anybody has ------------------------------------------------------------------


def test_the_more_entries_and_trades_there_are_the_less_is_compared(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Each of 100 trades sees one entry on each side of it, so none finds the three that it is.
    # Each of the entries sees one trade on each side of it.
    monkeypatch.setattr("fah.addon.hand.MOST", 100)
    entries = [bought(i, 10, 9_000) for i in range(100)]
    trades = [trade(i, i, "buy", 30, 27_000) for i in range(100)]
    assert {(len(h[0]), h[1]) for h in hands(entries, *trades) if h} == {(1, None), (2, None)}


def test_trades_of_other_goods_do_not_count(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("fah.addon.hand.MOST", 100)
    others = [trade(i, i, "buy", 30, 27_000, sku=LEATHER) for i in range(100)]
    entries = [bought(i, 10, 9_000) for i in range(3)]
    found = hands(entries, *others, trade(100, 60, "buy", 30, 27_000))
    assert found == [((100,), "take"), JOINED, JOINED]


@pytest.mark.parametrize("own", [0, 5 * DAY], ids=["when it came", "when it was read"])
def test_a_letter_sees_the_trades_of_both_moments(
    own: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("fah.addon.hand.MOST", 1)
    letter = sold(0, 20, 4_000, seen=5 * DAY)
    trades = [trade(i, i * HOUR, "sell", 20, 5_000) for i in range(1, 120)]
    assert hands([letter], trade(0, own, "sell", 20, 5_000), *trades) == [((0,), "take")]


def test_what_is_not_compared_is_asked_and_never_booked_beside_its_trade(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("fah.addon.hand.MOST", 0)
    for seed in range(300):
        entries, trades = some_world(seed)
        found = matched(entries, trades.values())
        used = {i for p in found if p.hand and p.hand.answer for i in p.hand.trades}
        for p in found:
            assert p.hand or not any(may_be(p, t) for i, t in trades.items() if i not in used)


@pytest.mark.parametrize(("letters", "logged"), [(8_000, 0), (1_000, 100)])
def test_an_item_with_a_hundred_variants_takes_no_time(letters: int, logged: int) -> None:
    variants = tuple(range(1_000, 1_100))
    entries = [sold(i, 1, 4_000, seen=HOUR, sku=None, choices=variants) for i in range(letters)]
    # So many of each variant, and one that is the trade of the first letter.
    trades = [trade(1, 0, "sell", 1, 4_000, sku=1_050)]
    for sku in variants:
        trades += [trade(sku * 100 + i, HOUR + i, "sell", 1, 4_000, sku=sku) for i in range(logged)]
    source = World(trades=trades).source()
    begin = time.perf_counter()
    found = match(source, entries)
    assert time.perf_counter() - begin < 5
    assert found[0].hand == Hand((1,), "take")
    assert all((p.hand is not None) == bool(logged) for p in found[1:])


def test_thousands_of_runs_with_thousands_of_crafts_take_no_time() -> None:
    entries = [made(i, 1) for i in range(16_000)]
    # The first trade takes the craft in the middle, and every run of the others has it inside.
    trades = [trade(1, 8_000, "craft_out", 1, 0, sku=BAG)]
    trades += [trade(i, i, "craft_out", 8_001, 0, sku=BAG) for i in range(2, 17)]
    source = World(trades=trades).source()
    begin = time.perf_counter()
    found = match(source, entries)
    assert time.perf_counter() - begin < 5
    assert [p.hand for p in found if p.hand and p.hand.answer] == [Hand((1,), "mine")]


@pytest.mark.parametrize("what", ["fits", "does not fit", "crafts"])
def test_thousands_of_entries_and_trades_take_no_time(what: str) -> None:
    if what == "crafts":
        entries = [made(i, 1) for i in range(5_000)]
        trades = [trade(i, i, "craft_out", 1, 0, sku=BAG) for i in range(5_000)]
    else:
        entries = [sold(i, 20, 4_000, seen=HOUR) for i in range(5_000)]
        trades = [trade(i, i, "sell", 20 if what == "fits" else 7, 4_000) for i in range(5_000)]
    source = World(trades=trades).source()
    begin = time.perf_counter()
    found = match(source, entries)
    assert time.perf_counter() - begin < 8
    assert all(p.hand and (p.hand.answer is None) == (what == "does not fit") for p in found)
