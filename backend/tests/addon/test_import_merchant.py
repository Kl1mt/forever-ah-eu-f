"""P18: visits to merchants, from the records of the addon to entries (spec 13 section 3.7)."""

from __future__ import annotations

import random
import time
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace
from typing import Any, NamedTuple

import pytest

from fah.addon.crafts import casts
from fah.addon.merchant import merchant
from fah.addon.model import (
    BLACKWATER,
    DAY,
    Closed,
    Correction,
    Found,
    LedgerChange,
    NewRow,
    Proposal,
    Row,
    ShopBuy,
    ShopSale,
    Tie,
)
from tests.addon.records import (
    ALDA,
    BAG,
    CLOTH,
    HOUR,
    POTION,
    SCALE,
    SWORD,
    T0,
    THREAD,
    Play,
    World,
    trade,
)

PEARL, ROBE = SCALE, BAG
UNKNOWN = 777  # an item the tool has never seen
SHIRTS = 100  # a recipe by its spell: 5 thread for a bag

# Row of a visit: (item, units, sell, price, pack)
Line = tuple[int, int, int, int, int]


class Seen(NamedTuple):
    found: Found
    bought: list[ShopBuy]
    sold: dict[str, ShopSale]

    @property
    def entries(self) -> list[tuple[int | None, int, int]]:
        """(sku, units, gold) of the sales."""
        return [(r.sku, r.qty, r.total) for p in self.found.proposals for r in p.rows]

    @property
    def ticked(self) -> list[bool]:
        return [p.ticked for p in self.found.proposals]


def read(world: World) -> Seen:
    reading = world.reading()
    return Seen(*merchant(reading, casts(reading)))


def stock(*skus: int, units: int = 20) -> list[Any]:
    """What the ledger holds: 20 units of each, bought two days before."""
    return [trade(i, -2 * DAY, "buy", units, units * 10, sku=s) for i, s in enumerate(skus, 1)]


def book(world: World, p: Proposal, *houses: tuple[int, int]) -> None:
    """Books a sale: all of it in the home house, or so many units in each house."""
    (row,) = p.rows
    parts = houses or ((111, row.qty),)
    price, ties = row.total // row.qty, tuple(Tie(r) for r in p.records)
    rows = [replace(row, house=house, qty=n, total=n * price) for house, n in parts]
    new = [NewRow(row, p.key, "", ties) for row in rows]
    world.apply(LedgerChange(rows=new, decisions=dict.fromkeys(p.records, "booked")))


def delete(world: World, *ids: int) -> None:
    """The user deletes these trades in the trade log: their links go, the decisions stay."""
    world.links = [k for k in world.links if k.trade_id not in ids]
    for i in ids:
        del world.trades[i]


# --- the tables of 3.7 --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("lines", "gold", "entries", "ticked"),
    [
        pytest.param([(CLOTH, -300, 33, 0, 0)], None, [(CLOTH, 300, 9_900)], [True], id="300 sold"),
        pytest.param(
            [(THREAD, -5, 2, 10, 1)],
            None,
            [(THREAD, 5, 10)],
            [True],
            id="for what he pays, not asks",
        ),
        pytest.param([(POTION, -1, 0, 0, 0)], None, [], [], id="a potion without a price"),
        pytest.param([(POTION, -2, 25, 0, 0)], 0, [], [], id="two potions that no gold paid for"),
        pytest.param(
            [(ROBE, -10, 30, 0, 0)], 90, [(ROBE, 3, 90)], [False], id="3 of 10 robes, not ticked"
        ),
        pytest.param(
            [(ROBE, -10, 30, 0, 0), (CLOTH, -10, 33, 0, 0)],
            420,
            [(ROBE, 10, 300), (CLOTH, 3, 99)],
            [False, False],
            id="gold for 10 robes and 3 cloth, neither ticked",
        ),
        pytest.param(
            [(POTION, -1, 25, 0, 0), (SWORD, -1, 5_000, 0, 0)],
            5_000,
            [(SWORD, 1, 5_000)],
            [False],
            id="just the gold of the sword",
        ),
        pytest.param(
            [(POTION, -1, 25, 0, 0), (ROBE, -1, 25, 0, 0), (SWORD, -1, 5_000, 0, 0)],
            25,
            [(POTION, 1, 25)],
            [False],
            id="just the gold of one of two: the first",
        ),
        pytest.param(
            [(CLOTH, -7, 5, 0, 0), (POTION, -3, 5, 0, 0)],
            47,
            [(CLOTH, 7, 35), (POTION, 3, 15)],
            [True, True],
            id="half a copper a unit less is enough",
        ),
        pytest.param(
            [(CLOTH, -7, 5, 0, 0), (POTION, -3, 5, 0, 0)],
            45,
            [(CLOTH, 7, 35), (POTION, 3, 15)],
            [True, True],
            id="just so much is enough",
        ),
        pytest.param(
            [(CLOTH, -7, 5, 0, 0), (POTION, -3, 5, 0, 0)],
            44,
            [(CLOTH, 7, 35), (POTION, 2, 10)],
            [False, False],
            id="a copper less than that is not",
        ),
        pytest.param(
            [(ROBE, -10, 30, 0, 0), (THREAD, -5, 1, 0, 0)],
            90,
            [(ROBE, 3, 90)],
            [False],
            id="nothing is left for the next line",
        ),
    ],
)
def test_what_left_the_bags_was_sold_as_far_as_the_gold_pays_for_it(
    lines: list[Line],
    gold: int | None,
    entries: list[tuple[int, int, int]],
    ticked: list[bool],
) -> None:
    play = Play()
    play.shop(100, *lines, rise=gold)
    seen = read(World(play))
    assert (seen.entries, seen.ticked) == (entries, ticked)


@pytest.mark.parametrize(
    ("line", "gold", "kept"),
    [
        pytest.param((PEARL, 3, 0, 0, 0), None, [(PEARL, 2, 400)], id="no price: found"),
        pytest.param((PEARL, 3, 200, 0, 0), 0, [(PEARL, 2, 400)], id="not paid for: found"),
        pytest.param((PEARL, 1, 200, 0, 0), None, [(PEARL, 1, 200)], id="one bought back"),
        pytest.param((PEARL, 2, 200, 0, 0), None, [], id="both bought back"),
        pytest.param((PEARL, 2, 200, 500, 1), None, [(PEARL, 2, 400)], id="bought as new goods"),
    ],
)
def test_pearls_that_come_a_day_after_two_were_sold(
    line: Line, gold: int | None, kept: list[tuple[int, int, int]]
) -> None:
    play = Play()
    play.shop(100, (PEARL, -2, 200, 0, 0))
    play.shop(DAY, line, fall=gold)
    seen = read(World(play))
    assert (seen.entries, seen.ticked) == (kept, [True] * len(kept))


def test_a_sword_that_was_bought_back_at_the_next_visit_was_never_sold() -> None:
    play = Play()
    play.shop(100, (SWORD, -1, 5_000, 0, 0))
    play.shop(300, (SWORD, 1, 5_000, 0, 0))
    seen = read(World(play, trades=stock(SWORD)))
    assert (seen.found, seen.bought) == (Found(), [])


def test_thread_that_crafts_used_in_the_visit_was_bought_too() -> None:
    play = Play()
    play.recipe(30, SHIRTS, BAG, 1, [(THREAD, 5)])
    for t in (50, 53, 56):
        play.cast(t, SHIRTS, 1, BAG)
    record = play.shop(100, (THREAD, 5, 0, 10, 1), (BAG, 3, 0, 0, 0)) + "-1"
    seen = read(World(play))
    # at the beginning of the visit, so before the crafts that used it
    assert seen.bought == [ShopBuy(record, 111, T0 + 40, THREAD, 20, 200)]
    assert seen.found == Found()  # the bags were made and not found


@pytest.mark.parametrize("units", [3, 1])
def test_nobody_paid_for_the_pearls_that_this_merchant_offers(units: int) -> None:
    play = Play()
    play.shop(100, (PEARL, units, 0, 500, 1), fall=0)
    assert read(World(play)) == (Found(), [], {})


@pytest.mark.parametrize(
    ("line", "gold", "units", "total"),
    [
        pytest.param((THREAD, 5, 0, 7, 2), None, 5, 18, id="2 for 7: 5 are 17.5, rounded half up"),
        pytest.param((THREAD, 5, 0, 7, 2), 11, 3, 11, id="gold for 3 of 5"),
        pytest.param((THREAD, 200, 0, 1, 100), 1, 149, 1, id="100 for 1: 150 would be 1.5, so 2"),
    ],
)
def test_the_price_of_a_pack(line: Line, gold: int | None, units: int, total: int) -> None:
    play = Play()
    play.shop(100, line, fall=gold)
    assert [(b.units, b.total) for b in read(World(play)).bought] == [(units, total)]


def test_the_gold_goes_from_line_to_line() -> None:
    play = Play()
    play.shop(100, (PEARL, 3, 0, 500, 1), (THREAD, 20, 0, 10, 1), fall=200)
    # Three pearls out of a clam: 200 copper buy none of them, but all of the thread.
    assert [(b.sku, b.units, b.total) for b in read(World(play)).bought] == [(THREAD, 20, 200)]


def test_gold_that_is_just_what_one_line_costs_was_paid_for_it() -> None:
    """A sword is bought back, and a pearl was found while the window was open."""
    play = Play()
    play.shop(100, (SWORD, -1, 5_000, 0, 0))
    play.shop(200, (PEARL, 1, 100, 0, 0), (SWORD, 1, 5_000, 0, 0), fall=5_000)
    seen = read(World(play, trades=stock(SWORD)))
    assert (seen.entries, seen.ticked) == ([(SWORD, 1, 5_000)], [False])


@pytest.mark.parametrize(
    ("gold", "back", "kept", "ticked"),
    [
        pytest.param(32, 3, 1, True, id="2 for the thread and 30 for the cloth"),
        pytest.param(22, 2, 4, False, id="2 for the thread and 20 for the cloth"),
    ],
)
def test_the_gold_of_a_visit_pays_for_new_goods_and_for_those_that_come_back(
    gold: int, back: int, kept: int, ticked: bool
) -> None:
    play = Play()
    sale = play.shop(100, (CLOTH, -4, 10, 0, 0)) + "-1"
    play.shop(200, (THREAD, 200, 0, 1, 100), (CLOTH, 3, 10, 0, 0), fall=gold)
    seen = read(World(play))
    assert [(b.units, b.total) for b in seen.bought] == [(200, 2)]
    assert [b.units for b in seen.sold[sale].back] == [back]
    assert (seen.entries, seen.ticked) == ([(CLOTH, kept, 10 * kept)], [ticked])


# --- what an entry says -------------------------------------------------------------------


def test_a_sale_stands_at_the_end_of_the_visit_and_has_no_house_yet() -> None:
    play = Play()
    play.shop(100, (UNKNOWN, -1, 5, 0, 0), (CLOTH, -4, 25, 0, 0), long=60)
    seen = read(World(play))
    (p,) = seen.found.proposals
    record = f"AAAA0001-{T0}-1-2"  # the second line of the visit
    assert (p.kind, p.key, p.records) == ("merchant", f"merchant:{record}", [record])
    assert (p.ts, p.place, p.guid, p.home) == (T0 + 100, (T0, 1, 2, "AAAA0001"), ALDA, 111)
    (row,) = p.rows
    assert (row.ts, row.house, row.side, row.cut) == (T0 + 100, None, "vendor_sell", 0)
    assert seen.sold[record] == ShopSale(record, ALDA, 111, T0 + 100, CLOTH, 4, 25, True)


def test_goods_that_nobody_paid_for_are_listed_when_the_ledger_holds_some() -> None:
    play = Play()
    first = play.shop(100, (POTION, -1, 0, 0, 0), (SWORD, -1, 0, 0, 0))
    play.shop(200, (POTION, -2, 25, 0, 0), rise=0)
    play.shop(300, (ROBE, -10, 30, 0, 0), rise=90)  # what gold paid for a part of is not listed
    notes = read(World(play, trades=stock(POTION, ROBE, units=1))).found.notes
    assert [(n.reason, n.kind, n.ts, n.sku, n.qty, n.total) for n in notes] == [
        ("no_price", "merchant", T0 + 100, POTION, 1, 0),
        ("no_price", "merchant", T0 + 200, POTION, 2, 0),
    ]
    assert (notes[0].key, notes[0].guid) == (f"merchant:{first}-1", ALDA)


def test_goods_the_tool_does_not_know_are_not_listed() -> None:
    play = Play()
    play.shop(100, (UNKNOWN, -3, 0, 0, 0), (UNKNOWN, -3, 25, 0, 0), (UNKNOWN, 3, 0, 10, 1))
    assert read(World(play, trades=stock(CLOTH))) == (Found(), [], {})


def test_a_line_that_is_decided_is_not_listed() -> None:
    play = Play()
    record = play.shop(100, (POTION, -1, 0, 0, 0)) + "-1"
    world = World(play, trades=stock(POTION))
    world.decisions = {record: "left"}
    assert read(world).found == Found()


# --- the crafts of a visit ----------------------------------------------------------------


def test_the_crafts_of_a_visit_are_known_by_their_numbers() -> None:
    play = Play()
    play.recipe(30, SHIRTS, BAG, 1, [(THREAD, 5)])
    # in the second in which the window opened, but before it
    before = int(play.cast(40, SHIRTS, 1, BAG, first=True).rsplit("-")[-1])
    play.cast(41, SHIRTS, 1, BAG, first=True)
    lines = [(THREAD, 10, 0, 10, 1), (BAG, 1, 0, 500, 1)]
    play.shop(100, *lines, after=before, fall=1_000)
    play.cast(100, SHIRTS, 1, BAG, first=True)  # in the second in which it closed
    # Only the second craft is in the visit: it used 5 thread and made the bag.
    assert [(b.sku, b.units) for b in read(World(play)).bought] == [(THREAD, 15)]


@pytest.mark.parametrize(
    ("why", "units"),
    [
        ("decided", 10),
        ("no product", 10),
        ("other session", 5),
        ("first record of its session", 10),
        ("hidden units", 5),
        ("hidden units back", 10),
    ],
)
def test_which_crafts_count_in_a_visit(why: str, units: int) -> None:
    play, other = Play(1), Play(db="BBBB0001")
    begun = other if why in ("other session", "first record of its session") else play
    begun.recipe(30, SHIRTS, None if why == "no product" else BAG, 1, [(THREAD, 5)])
    maker = other if why == "other session" else play
    cast = maker.add(50, "cast", spell=SHIRTS)
    play.shop(100, (THREAD, 5, 0, 10, 1), after=0, fall=1_000)
    if why == "hidden units":
        play.records[0]["need"] = [[THREAD, None]]
    if why == "hidden units back":
        play.add(51, "made", item=BAG, qty=1, back=[[THREAD, None]])
    world = World(play, other)
    if why == "decided":
        world.decisions[cast] = "left"
    # Whether a craft can be booked does not matter: it used its thread.
    assert [b.units for b in read(world).bought] == [units]


def test_a_craft_counts_in_one_visit_and_on_one_line() -> None:
    play = Play()
    play.recipe(30, SHIRTS, BAG, 1, [(THREAD, 5)])
    play.cast(50, SHIRTS)
    play.shop(100, (THREAD, 1, 0, 10, 1), (THREAD, 1, 0, 10, 1), after=0, fall=1_000)
    play.shop(200, (THREAD, 1, 0, 10, 1), after=0, fall=1_000)
    assert [b.units for b in read(World(play)).bought] == [6, 1, 1]


# --- goods that were bought back ----------------------------------------------------------


def sold_and_back(*back: int, trades: Iterable[Any] = ()) -> tuple[World, Play, list[str]]:
    """10 cloth sold at 25 each, and at each later visit so many of them bought back."""
    play = Play()
    records = [play.shop(100, (CLOTH, -10, 25, 0, 0)) + "-1"]
    for i, n in enumerate(back, 1):
        records.append(play.shop(100 + i * HOUR, (CLOTH, n, 25, 0, 0)) + "-1")
    return World(play, trades=trades or stock(CLOTH)), play, records


def test_an_open_sale_holds_the_lines_that_bought_units_back() -> None:
    world, _, records = sold_and_back(3, 2)
    seen = read(world)
    assert (seen.entries, seen.ticked) == ([(CLOTH, 5, 125)], [True])
    assert seen.found.proposals[0].records == records


def test_goods_take_nothing_back_from_the_sale_of_others() -> None:
    play = Play()
    play.shop(100, (CLOTH, -10, 33, 0, 0))
    play.shop(200, (SWORD, 1, 5_000, 0, 0))  # nobody saw it sold
    assert read(World(play, trades=stock(CLOTH))).entries == [(CLOTH, 10, 330)]


def test_the_newest_sale_loses_its_units_first() -> None:
    play = Play()
    old = play.shop(100, (CLOTH, -4, 25, 0, 0))
    new = play.shop(200, (CLOTH, -4, 30, 0, 0))
    play.shop(300, (CLOTH, 5, 30, 0, 0))
    seen = read(World(play))
    assert seen.entries == [(CLOTH, 3, 75)]
    assert [b.units for b in seen.sold[new + "-1"].back] == [4]
    assert [b.units for b in seen.sold[old + "-1"].back] == [1]


def test_what_was_bought_back_of_a_booked_sale_is_a_correction() -> None:
    world, play, records = sold_and_back()
    book(world, read(world).found.proposals[0])
    assert read(world).found == Found()
    first = play.shop(5_000, (CLOTH, 3, 25, 0, 0)) + "-1"
    second = play.shop(9_000, (CLOTH, 1, 25, 0, 0)) + "-1"
    world.add(play)
    (p,) = read(world).found.proposals
    assert (p.kind, p.key, p.records) == ("correction", f"correction:{first}", [first, second])
    assert (p.ts, p.place) == (T0 + 100, (T0, 2, 1, "AAAA0001"))
    assert (p.changes, p.rows, p.ticked) == ([Correction(2, -4, -100)], [], True)
    assert p.records[0] != records[0]


def test_a_correction_takes_no_units_that_were_booked_as_bought_back_before() -> None:
    world, play, _ = sold_and_back(3)
    book(world, read(world).found.proposals[0])  # 7 of the 10
    line = play.shop(9_000, (CLOTH, 2, 25, 0, 0)) + "-1"
    world.add(play)
    (p,) = read(world).found.proposals
    assert (p.records, p.changes, p.ticked) == ([line], [Correction(2, -2, -50)], True)


def test_a_correction_takes_the_units_on_blackwater_first() -> None:
    world, play, _ = sold_and_back(trades=[*stock(CLOTH), trade(2, -DAY, "buy", 9, 90, house=117)])
    book(world, read(world).found.proposals[0], (111, 6), (117, 4))
    play.shop(5_000, (CLOTH, 5, 25, 0, 0))
    world.add(play)
    (p,) = read(world).found.proposals
    assert world.trades[4].house_id == BLACKWATER
    assert p.changes == [Correction(4, -4, -100), Correction(3, -1, -25)]


@pytest.mark.parametrize(
    ("units", "back", "less"),
    [
        pytest.param(10, 3, 3, id="all of the sale is booked"),
        pytest.param(6, 3, 0, id="the ledger held 6, the rest was loot, 7 are left"),
        pytest.param(6, 5, 1, id="the ledger held 6, 5 are left"),
        pytest.param(7, 3, 0, id="the user has corrected the trade already"),
        pytest.param(20, 3, 3, id="the user has logged another sale with it"),
    ],
)
def test_a_correction_takes_what_the_trade_has_more_than_is_left_of_the_sale(
    units: int, back: int, less: int
) -> None:
    world, play, records = sold_and_back()
    book(world, read(world).found.proposals[0])
    world.trades[2] = replace(world.trades[2], qty=units, total=units * 25)
    line = play.shop(5_000, (CLOTH, back, 25, 0, 0)) + "-1"
    world.add(play)
    found = read(world).found
    assert [p.changes for p in found.proposals] == (
        [[Correction(2, -less, -less * 25)]] if less else []
    )
    assert found.shares == ({} if less else {line: records[0]})


def test_a_doubtful_line_without_a_correction_is_not_decided() -> None:
    world, play, _ = sold_and_back()
    book(world, read(world).found.proposals[0])
    world.trades[2] = replace(world.trades[2], qty=6, total=150)  # of 10: the rest was loot
    line = doubtful(world, play)
    assert read(world).found == Found()
    later = play.shop(9_000, (CLOTH, 3, 25, 0, 0)) + "-1"
    world.add(play)
    (p,) = read(world).found.proposals  # 5 are left, if both lines count
    assert (p.records, p.changes, p.ticked) == ([later, line], [Correction(2, -1, -25)], False)


def test_a_line_that_bought_back_two_booked_sales_is_one_correction() -> None:
    play = Play()
    play.shop(100, (CLOTH, -4, 25, 0, 0))
    play.shop(200, (CLOTH, -4, 30, 0, 0))
    world = World(play, trades=stock(CLOTH))
    for p in read(world).found.proposals:
        book(world, p)
    line = play.shop(300, (CLOTH, 5, 30, 0, 0)) + "-1"
    later = play.shop(400, (CLOTH, 2, 30, 0, 0)) + "-1"
    world.add(play)
    both, rest = read(world).found.proposals
    assert (both.records, both.ts) == ([line], T0 + 200)
    assert both.changes == [Correction(3, -4, -120), Correction(2, -1, -25)]
    assert (rest.records, rest.ts, rest.changes) == ([later], T0 + 100, [Correction(2, -2, -50)])


def doubtful(world: World, play: Play) -> str:
    """3 cloth out of a chest at the visit in which thread was bought for all the gold that went:
    nobody can say that none of the cloth was bought back."""
    line = play.shop(5_000, (THREAD, 20, 0, 10, 1), (CLOTH, 3, 25, 0, 0), fall=250) + "-2"
    world.add(play)
    return line


def test_a_line_the_gold_does_not_cover_takes_nothing_from_an_open_sale() -> None:
    world, play, records = sold_and_back()
    doubtful(world, play)
    seen = read(world)
    assert (seen.entries, seen.ticked) == ([(CLOTH, 10, 250)], [False])
    assert seen.found.proposals[0].records == records


def test_a_line_the_gold_does_not_cover_gives_a_correction_that_is_not_ticked() -> None:
    world, play, _ = sold_and_back()
    book(world, read(world).found.proposals[0])
    line = doubtful(world, play)
    (p,) = read(world).found.proposals
    assert (p.records, p.changes, p.ticked) == ([line], [Correction(2, -2, -50)], False)


def test_a_line_that_is_sure_leaves_a_doubtful_one_only_the_rest() -> None:
    world, play, records = sold_and_back()
    doubt = doubtful(world, play)
    line = play.shop(9_000, (CLOTH, 9, 25, 0, 0)) + "-1"
    world.add(play)
    seen = read(world)
    assert (seen.entries, seen.ticked) == ([(CLOTH, 1, 25)], [False])
    assert seen.found.proposals[0].records == [*records, line]
    assert [(b.record, b.units) for b in seen.sold[records[0]].back] == [(line, 9), (doubt, 1)]


@pytest.mark.parametrize("booked", [False, True], ids=["open", "booked"])
def test_what_was_surely_bought_back_did_not_come_with_a_doubtful_line(booked: bool) -> None:
    world, play, _ = sold_and_back()
    if booked:
        book(world, read(world).found.proposals[0])
    doubtful(world, play)
    line = play.shop(9_000, (CLOTH, 10, 25, 0, 0)) + "-1"
    world.add(play)
    entries = [(p.records, p.changes, p.ticked) for p in read(world).found.proposals]
    assert entries == ([([line], [Correction(2, -10, -250)], True)] if booked else [])


def test_buying_back_against_the_rule_read_word_by_word() -> None:
    """Every unit that was sold is looked at by itself: a line takes the newest ones before it,
    first the lines that are sure, then the doubtful ones."""
    doubts = 0
    for seed in range(300):
        rng, play = random.Random(seed), Play()
        units: list[tuple[int, str]] = []  # when and in which sale each one was sold
        back: dict[bool, list[tuple[int, str, int]]] = {True: [], False: []}
        for t in range(100, 100 * rng.randint(3, 12), 100):
            n, sure = rng.randint(1, 5), rng.random() < 0.6
            if rng.random() < 0.5:
                units += [(t, play.shop(t, (CLOTH, -n, 10, 0, 0)) + "-1")] * n
            else:
                more = [] if sure else [(THREAD, 1, 0, 9_000, 1)]  # out of a chest
                line = play.shop(t, (CLOTH, n, 10, 0, 0), *more, fall=10 * n) + "-1"
                back[sure].append((t, line, n))
        expected: Counter[tuple[str, str, bool]] = Counter()
        for sure in (True, False):
            for t, line, n in back[sure]:
                for unit in [u for u in reversed(units) if u[0] < t][:n]:
                    units.remove(unit)
                    expected[unit[1], line, sure] += 1
        seen = read(World(play)).sold.values()
        assert {(s.record, b.record, b.sure): b.units for s in seen for b in s.back} == expected
        doubts += any(not sure for *_, sure in expected)
    assert doubts > 100


# --- decided records ----------------------------------------------------------------------


def closed(world: World) -> Closed:
    seen = read(world)
    assert seen.found.proposals == []
    (only,) = seen.found.closed
    return only


def test_a_sale_that_was_left_out_is_closed_with_what_was_bought_back() -> None:
    world, play, records = sold_and_back(3)
    world.decisions = dict.fromkeys(records, "left")
    later = play.shop(9_000, (CLOTH, 6, 25, 0, 0)) + "-1"
    world.add(play)
    c = closed(world)
    assert (c.state, c.proposal.records) == ("left", [*records, later])
    assert [(r.qty, r.total) for r in c.proposal.rows] == [(1, 25)]
    assert read(world).found.shares == {later: records[0]}


def test_a_sale_whose_trade_was_deleted_is_closed() -> None:
    world, play, records = sold_and_back(3)
    book(world, read(world).found.proposals[0])
    delete(world, 2)
    later = play.shop(9_000, (CLOTH, 2, 25, 0, 0)) + "-1"
    world.add(play)
    c = closed(world)
    assert (c.state, c.proposal.records) == ("deleted", [*records, later])
    assert [(r.qty, r.total) for r in c.proposal.rows] == [(5, 125)]
    assert read(world).found.shares == {later: records[0]}


def test_a_closed_sale_that_was_bought_back_completely_is_not_listed() -> None:
    world, _, records = sold_and_back(10)
    world.decisions = {records[0]: "left"}
    found = read(world).found
    assert (found.proposals, found.closed) == ([], [])
    assert found.shares == {records[1]: records[0]}


def test_a_line_is_not_shared_while_another_sale_asks_for_it() -> None:
    play = Play()
    play.shop(100, (CLOTH, -4, 25, 0, 0))
    left = play.shop(200, (CLOTH, -4, 30, 0, 0)) + "-1"
    line = play.shop(300, (CLOTH, 5, 30, 0, 0)) + "-1"
    world = World(play)
    world.decisions = {left: "left"}
    found = read(world).found
    assert [(p.rows[0].qty, p.records[1:]) for p in found.proposals] == [(3, [line])]
    assert found.shares == {}


def test_a_correction_that_was_left_out_is_closed_and_the_next_one_is_new() -> None:
    world, play, _ = sold_and_back()
    book(world, read(world).found.proposals[0])
    left = play.shop(5_000, (CLOTH, 3, 25, 0, 0)) + "-1"
    world.add(play)
    world.decisions[left] = "left"
    c = closed(world)
    assert (c.state, c.proposal.kind, c.proposal.key) == (
        "left",
        "correction",
        f"correction:{left}",
    )
    assert (c.proposal.records, c.proposal.changes) == ([left], [Correction(2, -3, -75)])
    new = play.shop(9_000, (CLOTH, 1, 25, 0, 0)) + "-1"
    world.add(play)
    (p,) = read(world).found.proposals
    assert (p.records, p.changes) == ([new], [Correction(2, -1, -25)])


def test_a_line_that_was_left_out_still_counts_for_a_sale_that_is_open_again() -> None:
    world, _, records = sold_and_back(3)
    world.decisions = {records[1]: "left"}
    seen = read(world)
    assert (seen.entries, seen.found.proposals[0].records) == ([(CLOTH, 7, 175)], records)


def test_who_leaves_a_sale_out_is_not_asked_about_one_that_was_bought_back() -> None:
    play = Play()
    old = play.shop(100, (CLOTH, -4, 25, 0, 0)) + "-1"
    play.shop(200, (CLOTH, -4, 30, 0, 0))
    line = play.shop(300, (CLOTH, 5, 30, 0, 0)) + "-1"  # all of the second sale, 1 of the first
    world = World(play)
    (p,) = read(world).found.proposals
    assert p.records == [old, line]
    world.decisions = dict.fromkeys(p.records, "left")
    assert closed(world).proposal.rows == p.rows


def test_who_leaves_a_correction_out_is_not_asked_about_another_sale_of_its_line() -> None:
    world, play, _ = sold_and_back()
    book(world, read(world).found.proposals[0])
    play.shop(5_000, (CLOTH, -4, 30, 0, 0))
    line = play.shop(9_000, (CLOTH, 5, 30, 0, 0)) + "-1"  # all of the second sale, 1 of the first
    world.add(play)
    (p,) = read(world).found.proposals
    assert (p.records, p.changes) == ([line], [Correction(2, -1, -25)])
    world.decisions[line] = "left"
    assert closed(world).proposal.changes == p.changes


def one_line_of_two_sales() -> tuple[World, list[str]]:
    """4 cloth sold at 25 each, 4 at 30, both booked, then 5 bought back, which the gold of that
    visit does not cover: 4 of the second sale and 1 of the first."""
    play = Play()
    records = [play.shop(t, (CLOTH, -4, sell, 0, 0)) + "-1" for t, sell in ((100, 25), (200, 30))]
    world = World(play, trades=stock(CLOTH))
    for p in read(world).found.proposals:
        book(world, p)
    records.append(play.shop(300, (CLOTH, 5, 30, 0, 0), (THREAD, 20, 0, 10, 1), fall=250) + "-1")
    world.add(play)
    (p,) = read(world).found.proposals
    assert (p.records, p.changes) == (
        [records[2]],
        [Correction(3, -4, -120), Correction(2, -1, -25)],
    )
    return world, records


def test_a_line_that_is_booked_with_another_sale_counts_without_a_new_decision() -> None:
    world, (old, new, line) = one_line_of_two_sales()
    world.links = [replace(k, trade_id=3) for k in world.links if k.record_id == new]
    world.links.append(replace(world.links[0], record_id=line))
    del world.trades[2], world.decisions[old]
    world.decisions[line] = "booked"
    # The first sale is open again, the line stays with the second one.
    seen = read(world)
    assert (seen.entries, seen.ticked) == ([(CLOTH, 3, 75)], [True])
    assert seen.found.proposals[0].records == [old]


def test_what_is_put_back_with_a_deleted_sale_holds_no_line_of_another_trade() -> None:
    world, (old, new, line) = one_line_of_two_sales()
    world.links.append(replace(world.links[1], record_id=line))
    world.decisions[line] = "booked"
    assert [k.trade_id for k in world.links if k.record_id == new] == [3]
    delete(world, 2)
    c = closed(world)
    assert (c.state, c.proposal.records) == ("deleted", [old])
    assert [(r.qty, r.total) for r in c.proposal.rows] == [(3, 75)]


def test_a_sale_stays_doubtful_when_a_correction_with_that_line_was_left_out() -> None:
    world, play, _ = sold_and_back()
    world.decisions[doubtful(world, play)] = "left"
    seen = read(world)
    assert (seen.entries, seen.ticked) == ([(CLOTH, 10, 250)], [False])


def test_a_trade_that_is_no_sale_to_a_merchant_any_more_is_not_corrected() -> None:
    world, play, records = sold_and_back()
    book(world, read(world).found.proposals[0])
    world.trades[2] = replace(world.trades[2], side="sell")  # changed in the trade log
    line = play.shop(5_000, (CLOTH, 2, 25, 0, 0)) + "-1"
    world.add(play)
    assert read(world).found == Found(shares={line: records[0]})


def test_a_purchase_whose_trade_was_deleted_is_closed() -> None:
    play = Play()
    record = play.shop(100, (THREAD, 20, 0, 10, 1)) + "-1"
    world = World(play)
    world.decisions = {record: "booked"}  # its trade is gone
    c = closed(world)
    assert (c.state, c.proposal.kind, c.proposal.records) == ("deleted", "merchant", [record])
    assert (c.proposal.key, c.proposal.ts) == (f"merchant:{record}", T0 + 40)
    assert [(r.side, r.house, r.sku, r.qty, r.total) for r in c.proposal.rows] == [
        ("buy", 111, THREAD, 20, 200)
    ]
    assert [b.units for b in read(world).bought] == [20]


def test_a_purchase_that_is_booked_is_no_entry_and_still_known() -> None:
    play = Play()
    record = play.shop(100, (THREAD, 20, 0, 10, 1)) + "-1"
    world = World(play)
    row = Row(T0 + 40, 111, THREAD, "buy", 20, 200)
    new = NewRow(row, f"merchant:{record}", "", (Tie(record),))
    world.apply(LedgerChange(rows=[new], decisions={record: "booked"}))
    seen = read(world)
    assert (seen.found, [b.units for b in seen.bought]) == (Found(), [20])


# --- files that nobody has seen yet -------------------------------------------------------


ENTRIES = ("item", "link", "units", "sell", "price", "pack")
# Units sold, bought and listed of a visit that sold 4 cloth and bought 20 thread.
UNKNOWN_ENTRY = {
    "units": ([], [], []),
    "sell": ([], [20], [4]),
    "price": ([4], [], []),
    "pack": ([4], [], []),
}


@pytest.mark.parametrize("name", ENTRIES)
def test_an_entry_of_a_row_that_is_null_stops_nothing(name: str) -> None:
    play = Play()
    play.shop(100, (CLOTH, -4, 25, 0, 0), (THREAD, 20, 0, 10, 1))
    for row in play.records[0]["rows"]:
        row[ENTRIES.index(name)] = None
    del play.records[0]["npc"]  # the only field that may be missing
    seen = read(World(play, trades=stock(CLOTH, THREAD)))
    units = (
        [n for _, n, _ in seen.entries],
        [b.units for b in seen.bought],
        [n.qty for n in seen.found.notes],
    )
    assert units == UNKNOWN_ENTRY.get(name, ([4], [20], []))


def test_thousands_of_visits_take_no_time() -> None:
    play = Play()
    play.recipe(0, SHIRTS, BAG, 1, [(THREAD, 5)])
    for _ in range(4_000):
        play.add(5, "cast", spell=SHIRTS)
    for i in range(4_000):  # each says that all of the crafts were in it
        row = [CLOTH, None, -1 if i % 2 else 1, 25, 0, 0]
        play.add(9, "shop", **{"from": T0 + 5, "after": 0, "rise": 25, "fall": 25, "rows": [row]})
    reading = World(play).reading()
    done = casts(reading)
    begin = time.perf_counter()
    merchant(reading, done)
    assert time.perf_counter() - begin < 1
