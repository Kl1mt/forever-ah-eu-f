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
from fah.addon.interpret import interpret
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
    return list(deposits.lines(source, interpret(source)))


def block(head: str, lines: list[str]) -> list[str]:
    """What stands behind a head, and the lines below it."""
    at = next(i for i, line in enumerate(lines) if line.startswith(f"{head}: "))
    below = takewhile(lambda line: line.startswith("  "), lines[at + 1 :])
    return [lines[at].removeprefix(f"{head}: "), *(line.strip() for line in below)]


# --- against the formula -------------------------------------------------------------------

LEFT_OUT = "deposits not compared with the formula"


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
    assert lines[0] == f"deposits, {head}: 1 equal, 0 different"
    assert block(LEFT_OUT, lines) == ["none"]
    play.records[1]["dep"] += 1
    assert told({item: price}, play)[0] == f"deposits, {head}: 0 equal, 1 different"


def test_the_house_of_the_horde() -> None:
    play = Play(0, ORK)
    play.open(0)
    play.post(10, 1, 100, SWORD, [1], dep=6_000)
    assert block("deposits, Horde, 24 h", told({SWORD: 10_000}, play)) == ["1 equal, 0 different"]


def test_what_the_game_names_for_goods_that_do_not_stack_is_the_deposit_of_one() -> None:
    """9 pieces at a vendor price of 413 for 8 h: 9 times 82 were paid, and not 743."""
    play = visit()
    play.post(10, 9, 100, BAG, range(1, 10), dur=2, dep=82)
    assert block("deposits, Alliance, 8 h", told({BAG: 413}, play)) == ["1 equal, 0 different"]
    play.records[1]["dep"] = 743
    assert block("deposits, Alliance, 8 h", told({BAG: 413}, play)) == [
        "0 equal, 1 different",
        "1 x Bag (item 3), vendor price 4s 13c: formula 82c, game 7s 43c",
    ]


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
        "deposits, Alliance, 8 h: 0 equal, 1 different",
        f"  {bolts}: formula 9s, game 9s 1c",
        "deposits, Alliance, 24 h: 1 equal, 3 different",
        f"  {bolts}: formula 27s, game 27s 1c",
        "  1 x Sword (item 91), vendor price 1g: formula 60s, game 7c",
        "deposits, Blackwater, 24 h: 0 equal, 1 different",
        f"  {bolts}: formula 1g 35s, game 27s",
        f"{LEFT_OUT}: none",
    ]


def test_at_most_thirty_differences() -> None:
    play = visit()
    for item in range(1_000, 1_032):
        play.add(10 * (item - 999), "post", item=item, qty=1, dur=3, dep=7)
    lines = block("deposits, Alliance, 24 h", told(dict.fromkeys(range(1_000, 1_032), 100), play))
    assert lines[0] == "0 equal, 32 different"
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
    lines = told({SWORD: 100}, play)
    assert lines[0] == (
        f"{LEFT_OUT}: 2 without a deposit or a duration, 2 vendor price not known,"
        " 2 house not known"
    )


def test_a_post_that_the_game_asked_about() -> None:
    """It counts once, and not at all when the user did not mean it."""
    play = visit()
    play.post(10, 1, 100, SWORD, dep=6_000)
    play.add(10, "post_ask")
    play.post(13, 1, 100, SWORD, [1], dep=6_000, kind="post_yes")
    play.post(20, 1, 1, SWORD, dep=7)
    play.add(20, "post_ask")
    lines = told({SWORD: 10_000}, play)
    assert lines[0] == "deposits, Alliance, 24 h: 1 equal, 0 different"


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
        f"Alliance: {faction}; equal to the formula; visits: 2",
        f"Blackwater: {booty_bay}; equal to the formula; visits: 1",
        f"Alliance: 2 h 6s 50c, 8 h 26s, 24 h 78s 1c; formula {faction}; visits: 1",
        f"Blackwater: {faction}; formula {booty_bay}; visits: 1",
        "Alliance: 2 h 6s 50c, 8 h 26s, 24 h ?; not compared; visits: 1",
        "Alliance: 2 h ?, 8 h ?, 24 h ?; not compared; visits: 1",
        f"house not known: {faction}; not compared; visits: 1",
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
    assert line.endswith("equal to the formula; visits: 1")


# --- the gold that left the purse ----------------------------------------------------------


def purse(*plays: Play) -> list[str]:
    return block("gold paid at each visit, purse against records", told({}, *plays))


EQUAL = ["1 equal, 0 different", "not compared: none"]
MONDAY = "2026-12-28 18:00:00 UTC, Alliance"


def everything_paid(left: int) -> Play:
    """A visit with all that can cost gold, after which so much has left the purse."""
    play = visit(100_000)
    play.buy(10, 10, 900)
    play.bid(20, 7, 4_000, 4_000)
    play.bid(30, 8, 600, 4_000)
    play.bid(35, 9, 50, None)  # it has a starting bid only
    play.post(40, 9, 100, BAG, range(1, 10), dep=82)
    play.post(50, 20, 100, BOLT, [10], dep=2_700)
    play.add(60, "cancel", id=10, cost=45)
    play.add(61, "cancel", id=9)
    play.add(62, "gold", gold=100_000 - left)
    play.close(70)
    return play


def test_what_left_the_purse_is_what_the_records_say() -> None:
    """Of nine equal pieces each has its own deposit [A6], and a lower bid costs at once."""
    paid = 900 + 4_000 + 600 + 50 + 9 * 82 + 2_700 + 45
    assert purse(everything_paid(paid)) == EQUAL
    assert purse(everything_paid(paid + 5)) == [
        "0 equal, 1 different",
        f"{MONDAY}: purse 90s 38c, records 90s 33c (purchases 49s, bids 6s 50c, cancelling 45c,"
        " deposits 34s 38c)",
        "not compared: none",
    ]


def test_a_purchase_costs_what_its_letter_says() -> None:
    """At times that is not what the game had named."""
    play = visit(1_000)
    play.buy(10, 10, 900)
    play.add(12, "gold", gold=99)
    play.close(20)
    assert purse(play)[1] == f"{MONDAY}: purse 9s 1c, records 9s (purchases 9s)"
    play.won(400, 12, 10, 901)
    assert purse(play) == EQUAL


def test_goods_that_the_tool_does_not_know_cost_gold_too() -> None:
    play = visit(1_000)
    play.buy(10, 10, 300, item=77)
    goods = {"item": 78, "link": link(78), "name": "Unknown"}
    play.add(20, "bid", id=7, amount=400, buyout=400, **goods)
    play.add(21, "bid_ok", id=7)
    play.add(30, "bid", id=8, amount=200)  # the client could not tell what it is
    play.add(31, "bid_ok", id=8)
    play.add(31, "gold", gold=100)
    play.close(40)
    assert purse(play) == EQUAL


@pytest.mark.parametrize(
    "what", ["purchase", "purchase without a quote", "bid", "post", "post past the hook"]
)
def test_what_the_records_do_not_tell(what: str) -> None:
    """A click without an answer cost nothing, as far as they know, and neither did one without a
    price. When gold is gone all the same, the report shows it."""
    play = visit(1_000)
    if what == "purchase":
        play.buy(10, 10, 900)
        play.records.pop()
    elif what == "purchase without a quote":
        play.buy(10, 10, 900)
        del play.records[2]
    elif what == "bid":
        play.bid(10, 7, 900, 900)
        play.records.pop()
    elif what == "post":
        play.post(10, 1, 100, SWORD, dep=900)
    else:  # here it is the click that is missing, and with it the deposit
        play.add(10, "post_ok", id=1)
    play.add(14, "gold", gold=1_000)
    play.close(20)
    assert purse(play) == ["0 equal, 0 different", "not compared: none"]
    play.records[-2]["gold"] = 100
    assert purse(play) == [
        "0 equal, 1 different",
        f"{MONDAY}: purse 9s, records 0c (no payment)",
        "not compared: none",
    ]


def test_only_pieces_that_got_an_id_cost_a_deposit() -> None:
    play = visit(1_000)
    play.post(10, 3, 100, BAG, [1, 2], dep=100)
    play.add(12, "post_no")
    play.add(12, "gold", gold=800)
    play.close(20)
    assert purse(play) == EQUAL


@pytest.mark.parametrize(("closed", "different"), [(11, 0), (12, 0), (13, 1)])
@pytest.mark.parametrize("how", ["close", "end"])
def test_a_visit_that_ends_right_after_a_click(how: str, closed: int, different: int) -> None:
    """The gold for it comes too late for the addon, so nothing is said about a difference."""
    play = visit(1_000)
    play.post(1, 1, 100, SWORD, [1], dep=100)
    play.add(2, "gold", gold=900)
    play.post(10, 1, 100, SWORD, [2], dep=100)
    play.add(closed, "gold", gold=899)
    play.add(closed, how)
    lines = purse(play)
    left_out = "none" if different else "1 closed right after the last click"
    assert (lines[0], lines[-1]) == (f"0 equal, {different} different", f"not compared: {left_out}")
    play.records[-2]["gold"] = 800
    assert purse(play) == EQUAL


def test_every_visit_has_a_purse_of_its_own() -> None:
    """Between two of them the player goes to a merchant, or the opening of one was lost. One
    without a payment does not count."""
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
        "not compared: none",
    ]


@pytest.mark.parametrize("later", [False, True])
def test_the_game_can_hide_the_gold(later: bool) -> None:
    play = visit()
    del play.records[0]["gold"]
    play.buy(10, 1, 100)
    if later:
        play.add(12, "gold", gold=900)
    play.close(20)
    assert purse(play) == ["0 equal, 0 different", "not compared: 1 gold not known"]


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
