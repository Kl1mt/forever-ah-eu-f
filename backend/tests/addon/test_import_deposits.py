"""P18: what the auction house takes (spec 13 section 7, "Report"). The expected deposits are those
of spec 05 section 3 and of the check A6."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from itertools import takewhile
from typing import Any

import psycopg
import pytest

from fah.addon import deposits, store
from fah.db import users
from fah.db.migrate import migrate
from tests.addon.records import (
    BAG,
    BERT,
    BOLT,
    CATALOGUE,
    HOUR,
    LEATHER,
    NOW,
    ORK,
    SCALE,
    SWORD,
    Play,
    World,
    link,
    parts,
)

BOOTY_BAY: dict[str, Any] = {"npc": 15677, "maps": (1434, 1415)}
NOWHERE: dict[str, Any] = {"npc": 1, "maps": None}  # neither auctioneer nor map tell the house
LINEN = deposits.LINEN_CLOTH


def visit(gold: int = 0, **place: Any) -> Play:
    """A visit that begins with so much in the purse."""
    play = Play()
    play.open(0, **place)
    play.records[0]["gold"] = gold
    return play


def told(prices: Mapping[int, int], *plays: Play) -> list[str]:
    source = World(*plays, catalogue=replace(CATALOGUE, vendor_sell=prices)).source()
    return list(deposits.lines(source))


def block(head: str, lines: list[str]) -> list[str]:
    """What stands behind a head, and the lines below it."""
    at = next(i for i, line in enumerate(lines) if line.startswith(f"{head}: "))
    below = takewhile(lambda line: line.startswith("  "), lines[at + 1 :])
    return [lines[at].removeprefix(f"{head}: "), *(line.strip() for line in below)]


# --- against the formula -------------------------------------------------------------------

LEFT_OUT = "deposits not compared with the formula"
LEAST = "equal to the minimum of 1 copper"
FLOOR = "equal only when rounded down"
ROUNDED = "posts of several pieces, each of them rounded by itself"
SHOWN, NOT_SHOWN = "1 shown by the purse", "1 not shown by it"


@pytest.mark.parametrize(
    ("price", "units", "item", "dur", "place", "head", "deposit"),
    [
        (875, 1, SWORD, 2, {}, "Alliance, 8 h", 175),
        (10_000, 1, SWORD, 1, {}, "Alliance, 2 h", 500),
        (10_000, 1, SWORD, 3, {}, "Alliance, 24 h", 6_000),
        (10_000, 1, SWORD, 3, BOOTY_BAY, "Blackwater, 24 h", 30_000),
        (225, 20, BOLT, 3, {}, "Alliance, 24 h", 2_700),
        (225, 20, BOLT, 2, {}, "Alliance, 8 h", 900),
        (1, 20, BOLT, 1, {}, "Alliance, 2 h", 1),
        (0, 5, BOLT, 3, {}, "Alliance, 24 h", 1),
    ],
)
def test_the_examples_of_spec_05(
    price: int, units: int, item: int, dur: int, place: Any, head: str, deposit: int
) -> None:
    play = visit(**place)
    play.post(10, units, 100, item, [1], dur=dur, dep=deposit)
    lines = told({item: price}, play)
    assert lines[0] == f"deposits, {head}: 1 {'equal' if price else LEAST}"
    assert block(LEFT_OUT, lines) == ["none"]
    play.records[1]["dep"] += 1
    assert told({item: price}, play)[0] == f"deposits, {head}: 1 different"


@pytest.mark.parametrize(
    ("price", "dur", "deposit", "result"),
    [
        (413, 2, 82, FLOOR),  # 82.6
        (30, 1, 1, FLOOR),  # 1.5
        (412, 2, 82, "equal"),  # 82.4: to the nearest copper it is the same
        (2, 3, 1, "equal"),  # 1.2
        (1, 3, 1, LEAST),  # 0.6
        (19, 1, 1, LEAST),  # 0.95
        (20, 1, 1, "equal"),
    ],
)
def test_what_an_equal_deposit_proves(price: int, dur: int, deposit: int, result: str) -> None:
    """One that the game could have rounded to the nearest copper says nothing about that, and the
    minimum of 1 copper says nothing about the rate."""
    play = visit()
    play.post(10, 1, 100, SWORD, [1], dur=dur, dep=deposit)
    assert told({SWORD: price}, play)[0].endswith(f" h: 1 {result}")


def test_the_house_of_the_horde() -> None:
    play = Play(0, ORK)
    play.open(0)
    play.post(10, 1, 100, SWORD, [1], dep=6_000)
    assert block("deposits, Horde, 24 h", told({SWORD: 10_000}, play)) == ["1 equal"]


def test_what_the_game_names_for_goods_that_do_not_stack_is_the_deposit_of_one() -> None:
    """9 pieces at a vendor price of 413 for 8 h: 9 times 82 were paid, and not 743."""
    play = visit()
    play.post(10, 9, 100, BAG, range(1, 10), dur=2, dep=82)
    assert block("deposits, Alliance, 8 h", told({BAG: 413}, play)) == [f"1 {FLOOR}"]
    play.records[1]["dep"] = 743
    assert block("deposits, Alliance, 8 h", told({BAG: 413}, play)) == [
        "1 different",
        "1 x Bag (item 3), vendor price 4s 13c: formula 82c, game 7s 43c",
    ]


@pytest.mark.parametrize(
    ("price", "ids", "paid", "result"),
    [
        (413, 9, 738, SHOWN),
        (413, 9, 743, NOT_SHOWN),  # the game rounds the sum, and the visit is one that differs
        (415, 9, 747, "nothing to compare"),  # 83 each: no rounding shows
        (1, 7, 7, SHOWN),  # the minimum, for each of them
        (413, 1, 82, "nothing to compare"),
    ],
)
def test_whether_each_of_several_pieces_is_rounded_the_purse_tells(
    price: int, ids: int, paid: int, result: str
) -> None:
    play = visit(10_000)
    play.post(10, ids, 100, BAG, range(1, 1 + ids), dur=2, dep=max(1, price // 5))
    play.add(11, "gold", gold=10_000 - paid)
    play.close(20)
    assert block(ROUNDED, told({BAG: price}, play)) == [result]


def test_merchants_can_pay_another_price_than_the_item_data_say() -> None:
    """Then it is perhaps this price that the deposit follows [A19]."""
    play = visit()
    play.post(10, 1, 100, SWORD, [1], dep=3_462)
    play.close(20)
    play.shop(100, (SWORD, -1, 5_770, 0, 0), (BAG, -1, 7, 0, 0))
    play.shop(200, (SWORD, -1, 9_620, 0, 0), (SWORD, -1, 2_000, 0, 0), (SWORD, -1, 0, 0, 0))
    assert told({SWORD: 9_620}, play)[:2] == [
        "deposits, Alliance, 24 h: 1 different",
        "  1 x Sword (item 91), vendor price 96s 20c: formula 57s 72c, game 34s 62c;"
        " a merchant pays 20s: formula 12s; a merchant pays 57s 70c: formula 34s 62c",
    ]


def test_without_a_post_nothing_is_compared() -> None:
    lines = [f"{LEFT_OUT}: none", "deposits against the formula: nothing to compare"]
    assert sorted(told({SWORD: 100}, visit())[:2], reverse=True) == lines


def test_every_difference_once_per_item_house_and_duration() -> None:
    play = visit()
    play.post(10, 20, 100, BOLT, [1], dep=2_701)
    play.post(20, 10, 100, BOLT, [2], dep=1_351)
    play.post(30, 20, 100, BOLT, [3], dep=2_700)
    play.post(40, 20, 100, BOLT, [4], dep=901, dur=2)
    play.post(50, 1, 100, SWORD, [5], dep=7)
    play.close(60)
    play.open(100, **BOOTY_BAY)
    play.post(110, 20, 100, BOLT, [6], dep=2_700)
    lines = told({BOLT: 225, SWORD: 10_000}, play)
    bolts = "20 x Bolt (item 5), vendor price 2s 25c"
    assert lines[:8] == [
        "deposits, Alliance, 8 h: 1 different",
        f"  {bolts}: formula 9s, game 9s 1c",
        "deposits, Alliance, 24 h: 3 different, 1 equal",
        f"  {bolts}: formula 27s, game 27s 1c",
        "  1 x Sword (item 91), vendor price 1g: formula 60s, game 7c",
        "deposits, Blackwater, 24 h: 1 different",
        f"  {bolts}: formula 1g 35s, game 27s",
        f"{LEFT_OUT}: none",
    ]


def test_at_most_thirty_differences() -> None:
    play = visit()
    for item in range(1_000, 1_032):
        play.add(10 * (item - 999), "post", item=item, qty=1, dur=3, dep=7)
    lines = block("deposits, Alliance, 24 h", told(dict.fromkeys(range(1_000, 1_032), 100), play))
    assert lines[0] == "32 different"
    assert lines[30] == "1 x ? (item 1029), vendor price 1s: formula 60c, game 7c"
    assert lines[31:] == ["and 2 more"]


def test_what_cannot_be_compared_is_counted() -> None:
    play = visit()
    play.post(10, 1, 100, SWORD, [1], dep=None)
    play.post(20, 1, 100, SWORD, [2], dep=60)
    del play.records[-2]["dur"]
    play.post(30, 1, 100, LEATHER, [3], dep=60)
    play.add(40, "post", qty=1, dep=60, dur=3)
    play.close(50)
    play.open(100, **NOWHERE)
    play.post(110, 1, 100, SWORD, [4], dep=60)
    play.close(120)
    play.post(130, 1, 100, SWORD, [5], dep=60)  # the record of the opening was lost
    assert told({SWORD: 100}, play)[:2] == [
        "deposits against the formula: nothing to compare",
        f"{LEFT_OUT}: 2 without a deposit or a duration, 2 vendor price not known,"
        " 2 house not known",
    ]


def test_a_post_that_the_game_asked_about() -> None:
    """It counts once, and not at all when the user did not mean it."""
    play = visit()
    play.post(10, 1, 100, SWORD, dep=6_000)
    play.add(10, "post_ask")
    play.post(13, 1, 100, SWORD, [1], dep=6_000, kind="post_yes")
    play.post(20, 1, 1, SWORD, dep=7)
    play.add(20, "post_ask")
    lines = told({SWORD: 10_000}, play)
    assert lines[0] == "deposits, Alliance, 24 h: 1 equal"


def test_an_id_can_name_the_goods_of_another_post() -> None:
    """The addon could not tell what was posted, and the ids of two quick posts are not told
    apart. Compared with the price of a sword the deposit of a bag would be a difference."""
    play = visit()
    play.add(10, "post", qty=1, unit=100, dur=3, dep=60)
    play.add(11, "post_ok", id=1, item=SWORD, link=link(SWORD), unit=100)
    assert told({SWORD: 10_000}, play)[:2] == [
        "deposits against the formula: nothing to compare",
        f"{LEFT_OUT}: 1 vendor price not known",
    ]


@pytest.mark.db
def test_the_multipliers_are_those_of_the_houses(db: psycopg.Connection) -> None:
    migrate(db)
    rows = db.execute("SELECT house_id, deposit_mult FROM house WHERE enabled").fetchall()
    assert dict(rows) == deposits.MULTIPLIER


# --- 1,000 Linen Cloth at every visit ------------------------------------------------------


def test_the_deposit_of_a_thousand_linen_cloth() -> None:
    play = visit(probe=[650, 2_600, 7_800])
    for n, (probe, place) in enumerate(
        [
            ([650, 2_600, 7_800], {}),
            ([3_250, 13_000, 39_000], BOOTY_BAY),
            ([650, 2_600, 7_801], {}),
            ([650, 2_600, 7_800], BOOTY_BAY),
            ([650, 2_600, None], {}),
            (None, {}),
            ([650, 2_600, 7_800], NOWHERE),
        ],
        1,
    ):
        play.close(100 * n - 50)
        play.open(100 * n, probe=probe, **place)
    faction, booty_bay = "2 h 6s 50c, 8 h 26s, 24 h 78s", "2 h 32s 50c, 8 h 1g 30s, 24 h 3g 90s"
    probes = [
        line.removeprefix("deposit of 1,000 Linen Cloth, ")
        for line in told({LINEN: 13}, play)
        if "Linen Cloth" in line
    ]
    assert probes == [
        f"Alliance: {faction}; equal to the formula of a faction house; visits: 2",
        f"Blackwater: {booty_bay}; equal to the formula of Blackwater; visits: 1",
        f"Alliance: 2 h 6s 50c, 8 h 26s, 24 h 78s 1c; formula of a faction house {faction};"
        f" formula of Blackwater {booty_bay}; visits: 1",
        f"Blackwater: {faction}; equal to the formula of a faction house; visits: 1",
        "Alliance: 2 h 6s 50c, 8 h 26s, 24 h ?; not compared; visits: 1",
        "Alliance: 2 h ?, 8 h ?, 24 h ?; not compared; visits: 1",
        f"house not known: {faction}; equal to the formula of a faction house; visits: 1",
    ]
    without_a_price = told({}, play)
    assert (
        f"deposit of 1,000 Linen Cloth, Alliance: {faction}; not compared; visits: 2"
        in without_a_price
    )


def test_an_opening_that_is_written_twice_is_one_visit() -> None:
    """The second one comes half a second later, when the client knows more."""
    play = visit(probe=[None, None, None])
    play.open(1, probe=[650, 2_600, 7_800])
    [line] = [line for line in told({LINEN: 13}, play) if "Linen Cloth" in line]
    assert line.endswith("equal to the formula of a faction house; visits: 1")


# --- the gold that left the purse ----------------------------------------------------------


def purse(*plays: Play) -> list[str]:
    return block("gold paid at each visit, purse against records", told({}, *plays))


EQUAL = ["1 equal, 0 different", "not compared: none"]
MONDAY = "2026-12-28 18:00:00 UTC, Alliance"


def left_out(reason: str) -> list[str]:
    return ["nothing to compare", f"not compared: 1 {reason}"]


RECORDS = left_out("with records missing")
ANSWER = left_out("with clicks and answers that do not match")
PRICE = left_out("with a price not known")


def everything_paid(left: int, answer: int | None = None) -> Play:
    """A visit with all that can cost gold, after which so much has left the purse. `answer`: what
    the game names when it answers a cancellation, else the auction."""
    play = visit(100_000)
    play.buy(10, 10, 900)
    play.bid(20, 7, 4_000, 4_000)
    play.post(40, 9, 100, BAG, range(1, 10), dep=82)
    play.post(50, 20, 100, BOLT, [10], dep=2_700)
    for t, auction, cost in ((60, 10, 45), (61, 9, 0)):
        play.add(t, "cancel", id=auction, cost=cost)
        play.add(t, "gone", id=answer or auction)
    play.add(62, "gold", gold=100_000 - left)
    play.close(70)
    return play


def test_what_left_the_purse_is_what_the_records_say() -> None:
    """Of nine equal pieces each has its own deposit [A6]."""
    paid = 900 + 4_000 + 9 * 82 + 2_700 + 45
    assert purse(everything_paid(paid)) == EQUAL
    assert purse(everything_paid(paid, answer=111)) == EQUAL  # the house [A7]
    assert purse(everything_paid(paid + 5)) == [
        "0 equal, 1 different",
        f"{MONDAY}: purse 83s 88c, records 83s 83c (purchases 49s, cancelling 45c,"
        " deposits 34s 38c)",
        "not compared: none",
    ]


def test_a_purchase_costs_what_the_game_had_named() -> None:
    """The letter that comes later says what it was. Taken for the price that was named, it would
    hide that the game took another one."""
    play = visit(1_000)
    play.buy(10, 10, 900)
    play.add(12, "gold", gold=99)
    play.close(20)
    different = f"{MONDAY}: purse 9s 1c, records 9s (purchases 9s)"
    assert purse(play)[1] == different
    play.won(400, 12, 10, 901)
    assert purse(play)[1] == different
    play.records[5]["gold"] = 100
    assert purse(play) == EQUAL


def test_one_letter_for_the_purchases_of_two_visits() -> None:
    play = visit(1_000)
    for t, qty in ((10, 1), (40, 2)):
        play.buy(t, qty, 100 * qty, LEATHER)
        play.add(t + 2, "gold", gold=900 if t == 10 else 700)
        play.close(t + 10)
        play.open(t + 20)
        play.records[-1]["gold"] = 900 if t == 10 else 700
    play.won(400, 42, 3, 300, LEATHER)
    assert purse(play) == ["2 equal, 0 different", "not compared: 1 without a payment"]


def test_goods_that_the_tool_does_not_know_cost_gold_too() -> None:
    play = visit(1_000)
    play.buy(10, 10, 300, item=77)
    goods = {"item": 78, "link": link(78), "name": "Unknown"}
    play.add(20, "bid", id=7, amount=400, buyout=400, **goods)
    play.add(21, "bid_ok", id=7)
    play.add(30, "bid", id=8, amount=200)  # the client could not tell what it is
    play.add(31, "gold", gold=100)
    play.close(40)
    assert purse(play) == EQUAL


def test_a_bid_below_the_buyout_costs_at_once() -> None:
    """The server never answers it, and at times it vanishes: then it costs nothing."""
    play = visit(1_000)
    play.add(10, "bid", id=8, amount=600, buyout=4_000)
    play.add(15, "bid", id=9, amount=50)  # it has a starting bid only
    play.add(16, "gold", gold=350)
    play.close(20)
    assert purse(play) == EQUAL
    play.records[-2]["gold"] = 950
    assert purse(play) == ANSWER


def test_a_visit_without_a_payment_is_no_proof() -> None:
    play = visit(1_000)
    play.close(20)
    assert purse(play) == left_out("without a payment")


def purchase(play: Play) -> None:
    play.add(10, "buy", item=SWORD, qty=1)
    play.add(10, "quote", total=900)
    play.add(11, "buy_yes", item=SWORD, qty=1)


def purchase_without_a_quote(play: Play) -> None:
    play.add(10, "buy", item=SWORD, qty=1)
    play.add(11, "buy_yes", item=SWORD, qty=1)
    play.add(12, "buy_ok")


@pytest.mark.parametrize(
    ("write", "result"),
    [
        (purchase, ANSWER),
        (purchase_without_a_quote, PRICE),
        (lambda play: play.add(10, "buy_ok"), ANSWER),  # it was asked for at the visit before
        (lambda play: play.add(10, "bid", id=7, amount=900, buyout=900), ANSWER),
        (lambda play: play.add(10, "bid_ok", id=7), ANSWER),
        (lambda play: play.post(10, 1, 100, SWORD, dep=900), ANSWER),
        (lambda play: play.post(10, 1, 100, SWORD, [1], dep=None), PRICE),
        (lambda play: play.add(10, "post_ok", id=1), ANSWER),  # posted past the hook
        (lambda play: play.add(10, "cancel", id=1, cost=900), ANSWER),
        (
            lambda play: [play.add(10, k, id=1, cost=900) for k in ("cancel", "cancel", "gone")],
            ANSWER,
        ),
        (lambda play: [play.add(10, kind, id=1) for kind in ("cancel", "gone")], PRICE),
    ],
)
def test_a_click_an_answer_or_a_price_that_the_records_do_not_tell(
    write: Any, result: list[str]
) -> None:
    """When what was paid is other than they say, that is no news about the game."""
    play = visit(5_000)
    write(play)
    play.add(14, "gold", gold=4_123)
    play.close(20)
    assert purse(play) == result


def test_an_answer_that_comes_after_the_window_has_closed() -> None:
    """The import still gives the id to the post, but the addon does not see the gold any more. It
    is not known which of the two comes first."""
    play = visit(1_000)
    play.post(10, 2, 413, BAG, [1, 2], dur=2, dep=82)
    play.add(11, "gold", gold=836)
    play.post(20, 1, 100, SWORD, dep=700)
    play.close(21)
    play.add(22, "post_ok", id=3)
    prices = {BAG: 413, SWORD: 1_167}
    assert purse(play) == EQUAL and block(ROUNDED, told(prices, play)) == [SHOWN]
    play.records[4]["gold"] = 136
    assert purse(play) == ANSWER and block(ROUNDED, told(prices, play)) == [NOT_SHOWN]


def test_ids_of_one_post_before_and_after_the_window_has_closed() -> None:
    """The purse shows how two pieces were rounded, and not three."""
    play = visit(1_000)
    play.post(10, 3, 700, BAG, [1, 2], dur=1, dep=13)
    play.add(11, "gold", gold=974)
    play.close(12)
    play.add(13, "post_ok", id=3)
    assert purse(play) == EQUAL and block(ROUNDED, told({BAG: 270}, play)) == [SHOWN]
    # 2 x 13.3 are 26, and 3 x 13.3 are 39.9
    assert block(ROUNDED, told({BAG: 266}, play)) == ["nothing to compare"]


@pytest.mark.parametrize("record", [2, 3, 4, 5, 6])
def test_a_visit_of_which_records_are_missing(record: int) -> None:
    """A part of the file was damaged, or the upload was cut off."""
    play = visit(1_000)
    play.buy(10, 1, 300)
    play.add(12, "gold", gold=700)
    play.post(20, 1, 100, SWORD, [1], dep=200)
    play.add(21, "gold", gold=500)
    play.close(30)
    assert purse(play) == EQUAL
    del play.records[record : record + 2]
    assert purse(play) == RECORDS


@pytest.mark.parametrize(("later", "result"), [((), EQUAL), ((3,), ANSWER)])
def test_only_pieces_that_got_an_id_cost_a_deposit(
    later: tuple[int, ...], result: list[str]
) -> None:
    """After a series that broke off that is not certain: the next id can be that of another post,
    and the import gives it to this one."""
    play = visit(1_000)
    play.post(10, 3, 100, BAG, [1, 2], dep=100)
    play.add(12, "post_no")
    for number in later:
        play.add(12, "post_ok", id=number)
    play.add(13, "gold", gold=800)
    play.close(20)
    assert purse(play) == result


def refused(play: Play) -> None:
    play.post(10, 1, 100, SWORD, dep=900)
    play.add(11, "refused")


def failed(play: Play) -> None:
    purchase(play)
    play.add(12, "buy_no")


@pytest.mark.parametrize("write", [refused, failed])
def test_an_order_that_was_refused_costs_nothing_and_leaves_no_doubt(write: Any) -> None:
    play = visit(1_000)
    write(play)
    play.add(13, "gold", gold=500)
    play.close(20)
    assert purse(play)[:2] == [
        "0 equal, 1 different",
        f"{MONDAY}: purse 5s, records 0c (no payment)",
    ]


def test_an_error_after_a_post_can_be_about_something_else() -> None:
    """The post gets its id all the same."""
    play = visit(1_000)
    refused(play)
    play.add(12, "post_ok", id=1)
    play.add(13, "gold", gold=500)
    play.close(20)
    assert purse(play)[1] == f"{MONDAY}: purse 5s, records 9s (deposits 9s)"


@pytest.mark.parametrize("closed", [11, 12, 13])
@pytest.mark.parametrize("how", ["close", "end"])
def test_a_visit_that_ends_right_after_a_click(how: str, closed: int) -> None:
    """The gold for it comes too late for the addon, so nothing is said about a difference."""
    play = visit(1_000)
    play.post(1, 1, 100, SWORD, [1], dep=100)
    play.add(2, "gold", gold=900)
    play.post(10, 1, 100, SWORD, [2], dep=100)
    play.add(closed, "gold", gold=899)
    play.add(closed, how)
    if closed < 13:
        assert purse(play) == left_out("closed right after the last click")
    else:
        assert purse(play)[0] == "0 equal, 1 different"
    play.records[-2]["gold"] = 800
    assert purse(play) == EQUAL


def test_every_visit_has_a_purse_of_its_own() -> None:
    """Between two of them the player goes to a merchant, or the opening of one was lost."""
    play = visit(1_000)
    play.buy(10, 1, 100)
    play.add(12, "gold", gold=900)
    play.close(20)
    play.buy(50, 1, 100)
    play.add(52, "gold", gold=700)
    play.close(60)
    play.open(100)
    play.close(110)
    play.open(200, **BOOTY_BAY)
    play.records[-1]["gold"] = 5_000
    play.buy(210, 1, 100, SCALE)
    play.add(212, "gold", gold=4_800)
    play.close(220)
    other = Play(300, ORK, db="BBBB0001")
    other.open(300)
    other.records[0]["gold"] = 50
    other.buy(310, 1, 50)
    other.add(312, "gold", gold=0)
    other.close(320)
    assert purse(play, other) == [
        "2 equal, 1 different",
        "2026-12-28 18:03:20 UTC, Blackwater: purse 2s, records 1s (purchases 1s)",
        "not compared: 1 without a payment",
    ]


@pytest.mark.parametrize("later", [False, True])
def test_the_game_can_hide_the_gold(later: bool) -> None:
    play = visit()
    del play.records[0]["gold"]
    play.buy(10, 1, 100)
    if later:
        play.add(12, "gold", gold=900)
    play.close(20)
    assert purse(play) == left_out("gold not known")


def test_at_most_thirty_visits_have_a_line() -> None:
    play = Play()
    for t in range(0, 3_200, 100):
        play.open(t)
        play.add(t + 50, "gold", gold=7)
    lines = purse(play)
    assert lines[:2] == ["0 equal, 32 different", f"{MONDAY}: purse -7c, records 0c (no payment)"]
    assert lines[31:] == ["and 2 more", "not compared: none"]


# --- from the database ---------------------------------------------------------------------


@pytest.mark.db
def test_the_database_gives_the_gold_and_the_price_of_linen_cloth(db: psycopg.Connection) -> None:
    """The import has no use for either. The gold of a character that the user has switched off
    and that of another user do not count."""
    migrate(db)
    users.create_user(db, "Bob", "")
    prices = {LINEN: 13, SWORD: 10_000}
    for item, price in prices.items():
        db.execute(
            "INSERT INTO item (item_id, name, vendor_sell) VALUES (%s, 'x', %s)", (item, price)
        )
    one, two = visit(1_000), Play(HOUR, BERT, db="BBBB0001")
    for t in (10, 20):
        one.post(t, 1, 100, SWORD, [t], dep=100)
        one.add(t + 1, "gold", gold=1_000 - 10 * t)
    one.close(30)
    of_bob = Play(guid=ORK, db="CCCC0001")
    for play in (two, of_bob):
        play.open(HOUR)
        play.add(HOUR + 1, "gold", gold=5)
    with db.transaction():
        store.save(db, 1, parts(one, two), NOW)
        store.set_include(db, 1, BERT, False)
        store.save(db, 2, parts(of_bob), NOW)
        source = store.load(db, 1, NOW)
        whole = deposits.load(db, 1, source)
        assert source == store.load(db, 1, NOW)
    assert whole.records == World(one).source().records
    assert whole.catalogue.vendor_sell == prices
    assert replace(whole, records=source.records, catalogue=source.catalogue) == source
    db.execute("UPDATE item SET vendor_sell = NULL")
    db.execute("UPDATE addon_record SET payload = NULL WHERE kind = 'gold'")
    assert deposits.load(db, 1, source) == source
