"""P18: sales and lost deposits, from the letters to entries (spec 13 sections 3.4 and 3.5)."""

from __future__ import annotations

import time
import tracemalloc
from collections.abc import Iterator, Mapping
from dataclasses import replace
from typing import Any

import pytest

from fah.addon.auctions import auctions
from fah.addon.chunks import KINDS, NEEDED
from fah.addon.letters import read
from fah.addon.model import (
    ALLIANCE,
    BLACKWATER,
    DAY,
    HORDE,
    Auction,
    Catalogue,
    Closed,
    Found,
    LedgerChange,
    NewRow,
    Note,
    Proposal,
    Question,
    Row,
    Tie,
)
from fah.addon.sales import sales
from fah.ledger.core import share
from tests.addon.records import (
    AGILITY,
    ALDA,
    BAG,
    CATALOGUE,
    CLOTH,
    HOUR,
    LEATHER,
    ORK,
    SWORD,
    T0,
    TUNIC,
    Play,
    World,
    link,
    trade,
)

TWO = "BBBB0002"  # the saved file of a second computer
UNKNOWN = 777  # an item the tool has never seen
HOME: dict[str, Any] = {}
BOOTY_BAY: dict[str, Any] = {"npc": 15677, "maps": (1434, 1415)}
NOWHERE: dict[str, Any] = {"npc": 99_999, "maps": None}  # a visit whose house nobody knows
FROM_BLACKWATER: dict[str, Any] = {"from": "Blackwater Auction House"}
FROM_ALLIANCE: dict[str, Any] = {"from": "Alliance Auction House"}
SOMEBODY: dict[str, Any] = {"from": "Fremder Spieler"}
# The letter of a sale that is not paid out yet.
PENDING: dict[str, Any] = {
    "type": "seller_temp_invoice",
    "what": None,
    "name": "Cloth",
    "count": 8,
    "bid": 16_000,
}

LATE = 9 * DAY  # when all letters of a test are seen

# The same tunic with one more bonus id: another sku of the same name.
OTHER = "12001.12728"
TWINS = replace(
    CATALOGUE,
    skus={**CATALOGUE.skus, (TUNIC, OTHER): 103},
    items={**CATALOGUE.items, 103: TUNIC},
    names={**CATALOGUE.names, "tunic of agility": (103, 101)},
    begins={"tunic of the owl": (102, 101)},
)
# What the ledger holds before, so that a sale can be booked.
HELD = [
    trade(1, -DAY, "buy", 50, 500),
    trade(2, -DAY, "buy", 50, 500, house=BLACKWATER),
    trade(3, -DAY, "buy", 1, 10_000, sku=101),
    trade(4, -DAY, "buy", 1, 30_000, sku=103),
]


def settle(world: World, guid: str = ALDA) -> tuple[Found, list[Auction]]:
    reading = read(world.source(), guid)
    own = auctions(reading)
    return sales(reading, own), own


def found(world: World) -> Found:
    return settle(world)[0]


def proposed(world: World) -> list[Proposal]:
    """The entries in the order of time."""
    return sorted(found(world).proposals, key=lambda p: (p.ts, p.place))


def only(world: World) -> Proposal:
    [entry] = found(world).proposals
    return entry


def units_left(world: World) -> dict[int, int]:
    """Units of each own auction that no letter has settled."""
    return {a.id: a.left for a in settle(world)[1]}


def up(
    play: Play,
    t: int,
    auction: int,
    qty: int = 1,
    unit: int | None = 2_000,
    item: int = CLOTH,
    *,
    where: Mapping[str, Any] = HOME,
    **fields: Any,
) -> None:
    """One auction, put up in a visit of its own. It runs from a second after `t` on."""
    play.open(t, **where)
    play.post(t, qty, unit, item, [auction], **fields)
    play.close(t + 1)


def tunic(
    play: Play,
    t: int,
    auction: int,
    bonus: str = AGILITY,
    unit: int = 50_000,
    where: Mapping[str, Any] = HOME,
) -> None:
    goods = {"item": TUNIC, "link": link(TUNIC, bonus), "name": "Tunic of Agility", "unit": unit}
    play.open(t, **where)
    play.add(t, "post", qty=1, dur=3, dep=100, **goods)
    play.add(t + 1, "post_ok", id=auction, **goods)
    play.close(t + 1)


def tunic_sold(play: Play, came: int, t: int = LATE) -> str:
    return play.sold(t, came, 1, 50_000, item=TUNIC, bonus=AGILITY)


def book(world: World, entry: Proposal, **answers: Any) -> None:
    """What the booking of one entry writes. `answers`: its house or its sku."""
    row = replace(entry.rows[0], **answers)
    ties = tuple(map(Tie, [*entry.records, *entry.evidence]))
    decisions: Any = dict.fromkeys(entry.records, "booked")
    world.apply(LedgerChange(rows=[NewRow(row, entry.key, "", ties)], decisions=decisions))


def leave(world: World, *records: str) -> None:
    world.apply(LedgerChange(decisions=dict.fromkeys(records, "left")))


# --- the examples of 3.4 ------------------------------------------------------------------


def test_eight_of_twenty_units_are_sold() -> None:
    play = Play()
    up(play, 0, 7, 20, dep=900)
    letter = play.sold(9_000, 5_000, 8, 16_000, 800, dep=share(900, 8, 20), gold=15_560)
    assert play.records[-1]["dep"] == 360
    assert 15_560 == 16_000 + 360 - 800
    world = World(play)
    assert only(world) == Proposal(
        key=f"sale:{letter}",
        kind="sale",
        guid=ALDA,
        home=ALLIANCE,
        ts=T0 + 5_000,
        place=(T0, play.n, 0, "AAAA0001"),
        rows=[Row(T0 + 5_000, ALLIANCE, CLOTH, "sell", 8, 16_000, 800)],
        records=[letter],
        seen=T0 + 9_000,
        since=T0 + 1,
    )
    assert units_left(world) == {7: 12}


def test_the_posting_in_reach_decides_the_house_that_the_letter_does_not() -> None:
    play = Play()
    up(play, 0, 7, 20)  # on Monday, and never a letter
    up(play, 3 * DAY, 8, 20, where=BOOTY_BAY)  # on Thursday
    play.sold(LATE, 3 * DAY + 5_000, 8, 16_000, 0, **SOMEBODY)
    entry = only(World(play))
    assert (entry.rows[0].house, entry.questions) == (BLACKWATER, [])


def test_every_letter_keeps_its_own_cut() -> None:
    play = Play()
    up(play, 0, 7, 10, 33)
    for came in (5_000, 5_100, 5_200):
        play.sold(LATE, came, 1, 33, 1)
    play.sold(LATE, 5_300, 3, 99, 4)
    assert [p.rows[0].cut for p in proposed(World(play))] == [1, 1, 1, 4]


# --- what a letter says -------------------------------------------------------------------


def test_a_letter_without_a_cut_took_none() -> None:
    play = Play()
    up(play, 0, 7, 20)
    play.letter(LATE, 5_000, what="sold", name="Cloth", count=8, bid=16_000, **FROM_ALLIANCE)
    row = only(World(play)).rows[0]
    assert (row.house, row.qty, row.total, row.cut) == (ALLIANCE, 8, 16_000, 0)


@pytest.mark.parametrize("count", [0, None])
def test_a_letter_without_units_is_about_one(count: int | None) -> None:
    play = Play()
    up(play, 0, 7, 20)
    play.letter(LATE, 5_000, what="sold", type="seller", name="Cloth", count=count, bid=2_000)
    world = World(play)
    assert only(world).rows[0].qty == 1
    assert units_left(world) == {7: 19}


@pytest.mark.parametrize(
    ("fields", "note"),
    [
        ({"type": "seller", "count": 0, "bid": 2_000}, ("Cloth", 0, 2_000)),
        ({"type": "seller", "bid": 2_000}, ("Cloth", 0, 2_000)),
        ({"type": "seller", "count": 3}, ("Cloth", 3, 0)),
        ({"type": "seller", "count": 3, "bid": 6_000, "name": None}, (None, 3, 6_000)),
        ({"count": 3}, ("Cloth", 3, 0)),  # its subject was there, its invoice was not
    ],
)
def test_a_letter_taken_before_it_had_loaded_is_listed(
    fields: dict[str, Any], note: tuple[str | None, int, int]
) -> None:
    play = Play()
    up(play, 0, 7, 20)
    given: dict[str, Any] = {"what": "sold", "name": "Cloth", "part": 1} | fields
    letter = play.letter(LATE, 5_000, **given)
    world = World(play)
    want = Note(f"sale:{letter}", "not_loaded", "sale", ALDA, T0 + 5_000, None, *note)
    assert found(world) == Found(notes=[want])
    assert units_left(world) == {7: 20}
    leave(world, letter)
    assert found(world) == Found()


@pytest.mark.parametrize(("cut", "sold"), [(6_000, 1), (6_001, 0)])
def test_a_letter_that_takes_more_than_it_pays_is_damaged(cut: int, sold: int) -> None:
    """The ledger refuses such a sale, and with it the whole booking."""
    play = Play()
    play.sold(LATE, 5_000, 3, 6_000, cut)
    world = World(play)
    assert (len(proposed(world)), reasons(world)) == (sold, ["not_loaded"] * (1 - sold))


def test_a_letter_that_lacks_nothing_of_the_sale_is_no_worse_for_its_part() -> None:
    """Its subject had not loaded."""
    play = Play()
    play.sold(LATE, 5_000, 3, 6_000, part=1)
    assert only(World(play)).rows[0].qty == 3


def test_a_sale_that_is_not_paid_out_yet() -> None:
    play = Play()
    up(play, 0, 7, 20)
    letter = play.letter(9_000, 5_000, **PENDING)
    world = World(play)
    want = Note(f"sale:{letter}", "unpaid", "sale", ALDA, T0 + 5_000, None, "Cloth", 8, 16_000)
    assert found(world) == Found(notes=[want])
    assert units_left(world) == {7: 20}


@pytest.mark.parametrize(
    ("letter", "listed"),
    [
        ((5_000 + DAY, 8, 16_000, CLOTH), False),
        ((5_001 + DAY, 8, 16_000, CLOTH), True),
        ((4_995, 8, 16_000, CLOTH), False),  # both have the time of the sale
        ((4_994, 8, 16_000, CLOTH), True),  # that was another sale
        ((9_000, 4, 16_000, CLOTH), True),
        ((9_000, 8, 16_001, CLOTH), True),
        ((9_000, 8, 16_000, LEATHER), True),
    ],
)
def test_the_letter_with_the_money_ends_the_waiting(
    letter: tuple[int, int, int, int], listed: bool
) -> None:
    came, units, total, item = letter
    play = Play()
    play.letter(5_100, 5_000, **PENDING)
    play.sold(LATE, 3_000, 8, 16_000)  # paid long ago
    play.sold(LATE, came, units, total, item=item)
    assert [n.reason for n in found(World(play)).notes] == ["unpaid"] * listed


@pytest.mark.parametrize("fields", [{"what": "outbid"}, {"what": None}, {"what": "won"}])
def test_other_letters_are_nothing_here(fields: dict[str, Any]) -> None:
    play = Play()
    play.letter(9_000, 5_000, name="Cloth", count=8, bid=16_000, gold=16_000, **fields)
    play.won(9_000, 5_000, 8, 16_000)
    assert found(World(play)) == Found()


# --- the auction it was ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("sale", "taken"),
    [
        ({}, 8),
        ({"name": "Silk"}, 0),
        ({"name": "cloth"}, 0),  # the same text, not one that looks like it
        ({"total": 16_800}, 0),
        ({"total": 16_001}, 0),
        ({"came": -5}, 0),  # it was posted later
        ({"came": -4}, 8),  # the clocks of two records are a few seconds apart
    ],
)
def test_name_price_and_time_of_an_auction_must_fit(sale: dict[str, Any], taken: int) -> None:
    given: dict[str, Any] = {"name": "Cloth", "total": 16_000, "came": 5_000} | sale
    play = Play()
    up(play, 0, 7, 20)
    play.sold(LATE, given["came"], 8, given["total"], name=given["name"])
    assert units_left(World(play)) == {7: 20 - taken}


@pytest.mark.parametrize(("came", "asks"), [(1 + 27 * HOUR, True), (2 + 27 * HOUR, False)])
def test_an_auction_of_the_last_27_hours_comes_before_an_older_one(came: int, asks: bool) -> None:
    """The older one, of another item with this name, is not even asked for."""
    play = Play()
    tunic(play, 0, 7, OTHER)
    tunic(play, 20_000, 8)
    tunic_sold(play, came)
    assert bool(only(World(play, catalogue=TWINS)).questions) == asks


def test_older_ones_count_when_the_others_have_too_few_units() -> None:
    """The player was away for two days: one letter pays for all that was sold since then [A14]."""
    play = Play()
    up(play, 0, 7, 20)
    up(play, 30 * HOUR, 8, 20)
    play.sold(LATE, 50 * HOUR, 25, 50_000)
    assert units_left(World(play)) == {7: 15, 8: 0}


@pytest.mark.parametrize(("late", "taken"), [(0, 8), (1, 0)])
def test_a_letter_may_be_dated_when_the_mailbox_is_opened(late: int, taken: int) -> None:
    play = Play(-20 * DAY)
    up(play, -20 * DAY, 7, 20)
    came = -20 * DAY + 1 + 31 * DAY + late
    play.sold(came + 100, came, 8, 16_000)
    assert units_left(World(play)) == {7: 20 - taken}


def test_a_letter_takes_units_of_several_auctions_the_newest_first() -> None:
    play = Play()
    up(play, 100, 9, 5)
    up(play, 200, 7, 5)
    up(play, 200, 8, 5)  # in the same second: the higher number is the newer one
    play.sold(LATE, 5_000, 7, 14_000)
    world = World(play)
    assert only(world).rows[0].qty == 7  # one letter, one row
    assert units_left(world) == {9: 5, 7: 3, 8: 0}


def test_the_newest_one_whatever_is_known_about_it() -> None:
    play = Play()
    up(play, 0, 9)
    up(play, 100, 8, bid=1_000)
    up(play, 200, 7, where=NOWHERE)
    play.sold(LATE, 5_000, 2, 4_000)
    assert units_left(World(play)) == {9: 1, 8: 0, 7: 0}


def test_letters_take_their_units_in_the_order_of_their_arrival() -> None:
    play = Play()
    up(play, 0, 7)
    up(play, 10_000, 8)
    play.sold(LATE, 20_000, 1, 2_000)
    play.sold(LATE, 5_000, 1, 2_000)  # the second auction was not there yet
    assert units_left(World(play)) == {7: 0, 8: 0}


def test_a_letter_with_more_units_than_there_are_takes_what_is_there() -> None:
    play = Play()
    up(play, 0, 7, 5)
    play.sold(LATE, 5_000, 8, 16_000)
    play.sold(LATE, 6_000, 1, 2_000)  # nothing is left: known by its name
    world = World(play)
    assert [p.rows[0].qty for p in proposed(world)] == [8, 1]
    assert units_left(world) == {7: 0}


def test_an_auction_whose_units_nobody_knows_fits_a_letter_of_any_size() -> None:
    play = Play()
    play.open(0, **BOOTY_BAY)
    goods = {"item": CLOTH, "link": link(CLOTH), "name": "Cloth", "unit": 2_000}
    play.add(5, "post_ok", id=7, **goods)
    play.sold(LATE, 5_000, 300, 600_000, 0)
    play.sold(LATE, 6_000, 500, 1_000_000, 0)
    assert [p.rows[0].house for p in proposed(World(play))] == [BLACKWATER, BLACKWATER]


def test_nothing_is_taken_from_an_auction_older_than_one_of_unknown_size() -> None:
    play = Play()
    up(play, 0, 6, 20)
    play.open(10)
    goods = {"item": CLOTH, "link": link(CLOTH), "name": "Cloth", "unit": 2_000}
    play.add(15, "post_ok", id=7, **goods)
    play.close(16)
    up(play, 20, 8, 5)
    notice = play.add(1_400, "notice", what=4, id=7)
    play.sold(LATE, 5_000, 12, 24_000)
    world = World(play)
    assert units_left(world) == {6: 20, 7: 0, 8: 5}  # the game has told of the sale of 7
    assert only(world).evidence == [notice]


def test_a_letter_from_before_the_first_look_takes_nothing() -> None:
    """What the list showed is what was left then. The auction still tells item and house."""
    play = Play()
    play.open(5_000, **BOOTY_BAY)
    play.own(5_002, 7, 12, 2_000, 20 * HOUR)
    play.sold(LATE, 5_001, 8, 16_000, 0)
    play.sold(LATE, 5_002, 3, 6_000, 0)
    world = World(play)
    assert [p.rows[0].house for p in proposed(world)] == [BLACKWATER, BLACKWATER]
    assert units_left(world) == {7: 9}


@pytest.mark.parametrize(
    ("unit", "total", "taken"),
    [
        (1_000, 500, 1),
        (1_000, 700, 1),
        (1_000, 1_000, 1),
        (1_000, 499, 0),
        (1_000, 1_001, 0),
        (None, 500, 1),
        (None, 90_000, 1),
        (None, 499, 0),
    ],
)
def test_a_bid_wins_at_any_price_from_the_first_bid_to_the_buyout(
    unit: int | None, total: int, taken: int
) -> None:
    play = Play()
    up(play, 0, 7, 1, unit, SWORD, bid=500)
    play.sold(LATE, 5_000, 1, total, item=SWORD)
    assert units_left(World(play)) == {7: 1 - taken}


def test_several_units_for_a_bid() -> None:
    """The bid is that for one unit, and the total need not be a multiple of the units."""
    play = Play()
    up(play, 0, 7, 20, 1_000, bid=500)
    play.sold(LATE, 5_000, 3, 1_499)
    play.sold(LATE, 6_000, 3, 1_501)
    play.sold(LATE, 7_000, 3, 3_001)
    assert units_left(World(play)) == {7: 17}


def test_one_at_this_price_goes_before_a_newer_one_that_takes_bids() -> None:
    play = Play()
    up(play, 0, 7, 1, 5_000, SWORD)
    up(play, 100, 8, 1, 9_000, SWORD, bid=500)
    play.sold(LATE, 5_000, 1, 5_000, item=SWORD)
    assert units_left(World(play)) == {7: 0, 8: 1}


@pytest.mark.parametrize(
    ("came", "units", "left"),
    [(5_600, 4, {7: 1, 8: 20}), (5_600, 8, {7: 0, 8: 17}), (5_601, 4, {7: 5, 8: 16})],
)
def test_one_that_was_posted_after_the_sale_comes_last(
    came: int, units: int, left: dict[int, int]
) -> None:
    """The sale was made an hour before its letter came."""
    play = Play()
    up(play, 0, 7, 5)
    up(play, 2_000, 8, 20)
    play.sold(LATE, came, units, units * 2_000)
    assert units_left(World(play)) == left


def test_one_that_takes_bids_goes_before_one_that_was_posted_after_the_sale() -> None:
    play = Play()
    up(play, 0, 7, 1, 9_000, SWORD, bid=500)
    up(play, 2_000, 8, 1, 5_000, SWORD)
    play.sold(LATE, 5_600, 1, 5_000, item=SWORD)
    assert units_left(World(play)) == {7: 0, 8: 1}


def test_an_auction_that_tells_no_price_fits_no_letter() -> None:
    play = Play()
    play.open(0, **BOOTY_BAY)
    play.own(2, 7, 12, None, 20 * HOUR)
    play.sold(LATE, 5_000, 1, 2_000, 0)
    world = World(play)
    assert units_left(world) == {7: 12}
    assert only(world).rows[0].house is None


# --- its house ------------------------------------------------------------------------------


def test_the_house_of_the_letter_comes_before_that_of_a_posting() -> None:
    play = Play()
    up(play, 0, 7, 20, where=BOOTY_BAY)
    play.sold(LATE, 5_000, 8, 16_000, 0, **FROM_ALLIANCE)
    world = World(play)
    assert only(world).rows[0].house == ALLIANCE
    assert units_left(world) == {7: 20}


@pytest.mark.parametrize(("cut", "house"), [(100, ALLIANCE), (101, BLACKWATER)])
def test_the_cut_tells_from_which_house_a_sale_came(cut: int, house: int) -> None:
    play = Play()
    up(play, 0, 7)
    up(play, 100, 8, where=BOOTY_BAY)
    play.sold(LATE, 5_000, 1, 2_000, cut)
    world = World(play)
    entry = only(world)
    assert (entry.rows[0].house, entry.questions) == (house, [])
    assert units_left(world) == ({7: 0, 8: 1} if house == ALLIANCE else {7: 1, 8: 0})


def test_an_auction_of_a_house_that_nobody_knows_fits_every_letter() -> None:
    play = Play()
    up(play, 0, 7, where=NOWHERE)
    play.sold(LATE, 5_000, 1, 2_000, 300)
    world = World(play)
    entry = only(world)
    assert (entry.rows[0].house, entry.questions) == (BLACKWATER, [])
    assert units_left(world) == {7: 0}


def test_the_house_that_one_of_the_auctions_knows() -> None:
    play = Play()
    up(play, 0, 7, where=BOOTY_BAY)
    up(play, 100, 8, where=NOWHERE)
    notice = play.add(1_400, "notice", what=4, id=8)
    play.sold(LATE, 5_000, 1, 2_000, 0)
    entry = only(World(play))
    assert (entry.rows[0].house, entry.questions) == (BLACKWATER, [])
    assert entry.evidence == [notice]  # nothing is left open


def test_a_visit_of_an_unknown_house_is_one_question() -> None:
    play = Play()
    first = play.open(0, **NOWHERE)
    play.post(5, 20, 2_000, CLOTH, [7])
    play.post(9, 20, 500, LEATHER, [8])
    play.sold(LATE, 5_000, 8, 16_000, 0)
    play.sold(LATE, 6_000, 1, 500, 0, LEATHER)
    world = World(play)
    [one, two] = proposed(world)
    asked = Question(f"house:{first}", "house", (111, 117), "Cloth")
    assert (one.questions, one.rows[0].house, one.name) == ([asked], None, None)
    assert two.questions == [replace(asked, name="Leather")]
    world.asks_house = False  # a user who does not trade on Blackwater
    assert [(p.questions, p.rows[0].house) for p in proposed(world)] == [([], ALLIANCE)] * 2


def test_of_two_visits_the_question_is_about_that_of_the_newest_auction() -> None:
    play = Play()
    up(play, 0, 7, 20, where=NOWHERE)
    last = play.open(1_000, **NOWHERE)
    play.post(1_005, 20, 2_000, CLOTH, [8])
    play.sold(LATE, 5_000, 8, 16_000, 0)
    assert [q.id for q in only(World(play)).questions] == [f"house:{last}"]


def test_without_a_posting_the_name_is_the_cause_of_the_question() -> None:
    play = Play(guid=ORK)
    play.sold(LATE, 5_000, 8, 16_000, 0)
    world = World(play)
    [entry] = settle(world, ORK)[0].proposals
    choices = (HORDE, BLACKWATER)
    want = Question(f"house:{ORK}:cloth", "house", choices, "Cloth")
    assert entry.questions == [want]


# --- its item --------------------------------------------------------------------------------


def test_the_posting_tells_the_item_in_every_language() -> None:
    play = Play()
    goods = {"item": CLOTH, "link": link(CLOTH), "name": "Stoff", "unit": 2_000}
    play.open(0)
    play.add(5, "post", com=1, qty=20, dur=3, **goods)
    play.add(6, "post_ok", id=7, **goods)
    play.sold(LATE, 5_000, 8, 16_000, name="Stoff")
    entry = only(World(play))
    assert (entry.rows[0].sku, entry.questions, entry.name) == (CLOTH, [], None)


def test_without_a_posting_the_item_is_looked_up_by_its_name() -> None:
    play = Play()
    play.sold(LATE, 5_000, 1, 50_000, item=TUNIC, bonus=AGILITY)
    entry = only(World(play))
    assert (entry.rows[0].sku, entry.questions, entry.name) == (101, [], None)


@pytest.mark.parametrize(
    ("name", "choices"),
    [
        ("Tunic of Agility", (101, 103)),  # two skus of that name
        ("Tunic of the Owl", (101, 102)),  # no sku of that name, but its item is known
        ("Fremdes Ding", ()),  # the user searches
    ],
)
def test_a_name_that_does_not_tell_the_item_is_a_question(
    name: str, choices: tuple[int, ...]
) -> None:
    play = Play()
    play.sold(LATE, 5_000, 1, 50_000, name=name)
    play.sold(LATE, 6_000, 1, 40_000, name=name)
    [one, two] = proposed(World(play, catalogue=TWINS))
    cause = f"sku:{name.lower()}:{','.join(map(str, choices))}"
    asked = Question(cause, "sku", choices, name)
    assert (one.questions, one.rows[0].sku, one.name) == ([asked], None, name)
    assert two.questions == [asked]


def test_a_sale_of_an_unknown_item_and_house_asks_for_both() -> None:
    play = Play()
    play.sold(LATE, 5_000, 1, 6, 0, name="Fremdes Ding")
    entry = only(World(play))
    assert [q.id for q in entry.questions] == ["sku:fremdes ding:", f"house:{ALDA}:fremdes ding"]


def test_goods_without_a_sku_wait_and_are_tried_again() -> None:
    goods = {"item": UNKNOWN, "link": link(UNKNOWN), "name": "Strange thing", "unit": 500}
    play = Play()
    play.open(0)
    play.add(5, "post", com=1, qty=20, dur=3, dep=60, **goods)
    play.add(6, "post_ok", id=7, **goods)
    sale = play.sold(LATE, 5_000, 8, 4_000, name="Strange thing")
    slots = [[UNKNOWN, link(UNKNOWN), 12, "Strange thing"]]
    text: dict[str, Any] = {"what": "expired", "name": "Strange thing", "seen": T0 + LATE}
    left = round(30 - (LATE - DAY - 6) / DAY, 5)
    lost = play.add(LATE, "letter", left=left, att=slots, **text)
    world = World(play)
    want = Note(f"sale:{sale}", "item", "sale", ALDA, T0 + 5_000, None, "Strange thing", 8, 4_000)
    other = Note(f"lost:{lost}", "item", "lost", ALDA, T0 + DAY + 6, None, "Strange thing", 12, 36)
    assert found(world) == Found(notes=[want, other])
    assert units_left(world) == {7: 0}
    world.catalogue = replace(
        CATALOGUE,
        skus={**CATALOGUE.skus, (UNKNOWN, ""): 700},
        items={**CATALOGUE.items, 700: UNKNOWN},
        commodities={*CATALOGUE.commodities, UNKNOWN},
    )
    assert [(p.kind, p.rows[0].sku) for p in proposed(world)] == [("sale", 700), ("lost", 700)]
    assert found(world).notes == []


# --- sales that several auctions fit ---------------------------------------------------------


def skus(world: World) -> list[tuple[int | None, bool]]:
    """The item of each sale, and whether it has a question."""
    return [(p.rows[0].sku, bool(p.questions)) for p in proposed(world) if p.kind == "sale"]


def test_nobody_is_asked_when_all_of_it_was_sold() -> None:
    play = Play()
    tunic(play, 10, 7)
    tunic(play, 20, 8, OTHER)
    tunic_sold(play, 8_000)
    tunic_sold(play, 19_000)
    world = World(play, catalogue=TWINS)
    assert skus(world) == [(103, False), (101, False)]
    assert units_left(world) == {7: 0, 8: 0}


def test_with_more_auctions_than_letters_every_letter_asks() -> None:
    """For itself, and not with what the guess for another one has left."""
    play = Play()
    tunic(play, 10, 7)
    tunic(play, 20, 8, OTHER)
    tunic(play, 30, 9)
    letters = [tunic_sold(play, 8_000), tunic_sold(play, 19_000)]
    entries = proposed(World(play, catalogue=TWINS))
    name = "Tunic of Agility"
    assert [p.questions for p in entries] == [
        [Question(f"sku:{letter}", "sku", (101, 103), name)]
        for letter, came in zip(letters, (8_000, 19_000), strict=True)
    ]
    assert [(p.rows[0].sku, p.rows[0].house, p.name) for p in entries] == [(None, 111, name)] * 2


def test_the_choices_come_in_the_order_of_their_numbers() -> None:
    play = Play()
    tunic(play, 10, 7)
    tunic(play, 20, 8, OTHER)
    tunic_sold(play, 8_000)
    skus, items = {**TWINS.skus, (TUNIC, OTHER): 104}, {**TWINS.items, 104: TUNIC}
    catalogue = replace(TWINS, skus=skus, items=items)
    [question] = only(World(play, catalogue=catalogue)).questions
    assert question.choices == (101, 104)


def test_what_came_back_tells_which_one_was_sold() -> None:
    play = Play()
    tunic(play, 10, 7)
    tunic(play, 20, 8, OTHER)
    tunic_sold(play, 8_000)
    play.back(LATE, 21 + DAY, 1, TUNIC, bonus=AGILITY)
    world = World(play, catalogue=TWINS)
    entries = [(p.kind, p.rows[0].sku, p.questions) for p in proposed(world)]
    assert entries == [("sale", 103, []), ("lost", 101, [])]


@pytest.mark.parametrize(("first", "second"), [(101, 103), (103, 101)])
def test_the_answer_for_one_letter_counts_for_the_next(first: int, second: int) -> None:
    play = Play()
    tunic(play, 10, 7)
    tunic(play, 20, 8, OTHER)
    tunic_sold(play, 8_000, 9_000)
    world = World(play, trades=HELD, catalogue=TWINS)
    assert skus(world) == [(None, True)]
    book(world, only(world), sku=first)
    assert units_left(world) == ({7: 0, 8: 1} if first == 101 else {7: 1, 8: 0})
    tunic_sold(play, 19_000)
    world.add(play)
    assert skus(world) == [(second, False)]


def test_the_same_with_two_houses() -> None:
    play = Play()
    up(play, 0, 7, 1, 6)
    up(play, 100, 8, 1, 6, where=BOOTY_BAY)
    letter = play.sold(9_000, 8_000, 1, 6, 0)
    world = World(play, trades=HELD)
    entry = only(world)
    want = Question(f"house:{letter}", "house", (111, 117), "Cloth")
    assert (entry.questions, entry.rows[0].house, entry.rows[0].sku) == ([want], None, CLOTH)
    assert entry.name is None  # the item is known
    world.asks_house = False  # both houses were used, whatever the setting says
    assert only(world).questions == [want]
    book(world, entry, house=BLACKWATER)
    assert units_left(world) == {7: 1, 8: 0}
    play.sold(LATE, 19_000, 1, 6, 0)
    world.add(play)
    entry = only(world)
    assert (entry.questions, entry.rows[0].house) == ([], ALLIANCE)


def test_a_booked_sale_was_not_about_an_auction_of_another_house() -> None:
    """But maybe about one whose house nobody knows."""
    play = Play()
    up(play, 0, 7, 1, 6)
    up(play, 100, 8, 1, 6, where=NOWHERE)
    up(play, 200, 9, 1, 6, where=BOOTY_BAY)
    play.sold(9_000, 8_000, 1, 6, 0)
    world = World(play, trades=HELD)
    book(world, only(world), house=ALLIANCE)
    assert units_left(world) == {7: 1, 8: 0, 9: 1}


def test_nobody_is_asked_for_the_house_when_all_of_it_was_sold() -> None:
    play = Play()
    up(play, 0, 7, 1, 6)
    up(play, 100, 8, 1, 6, where=BOOTY_BAY)
    play.sold(LATE, 8_000, 1, 6, 0)
    play.sold(LATE, 19_000, 1, 6, 0)
    entries = proposed(World(play))
    assert [(p.rows[0].house, p.questions) for p in entries] == [(BLACKWATER, []), (ALLIANCE, [])]


def test_a_letter_that_names_its_house_need_not_ask() -> None:
    play = Play()
    up(play, 0, 7, 1, 6)
    up(play, 100, 8, 1, 6, where=BOOTY_BAY)
    play.sold(LATE, 8_000, 1, 6, 0, **FROM_BLACKWATER)
    entry = only(World(play))
    assert (entry.questions, entry.rows[0].house) == ([], BLACKWATER)


def test_a_sale_can_ask_for_its_item_and_its_house() -> None:
    play = Play()
    tunic(play, 10, 7, unit=6)
    tunic(play, 20, 8, OTHER, unit=6, where=BOOTY_BAY)
    letter = play.sold(LATE, 8_000, 1, 6, 0, TUNIC, bonus=AGILITY)
    entry = only(World(play, catalogue=TWINS))
    assert [q.id for q in entry.questions] == [f"sku:{letter}", f"house:{letter}"]


def three_in_a_row() -> Play:
    """Three tunics of two kinds, posted 20 hours apart, and two letters: the first is about one of
    the first two auctions, the second about one of the last two."""
    play = Play()
    tunic(play, 0, 7)
    tunic(play, 20 * HOUR, 8, OTHER)
    tunic(play, 40 * HOUR, 9)
    tunic_sold(play, 25 * HOUR)
    tunic_sold(play, 45 * HOUR)
    return play


@pytest.mark.parametrize(
    ("back", "sold"),
    [
        (1 + DAY, [103, 101]),  # the first one came back: that decides one letter after the other
        (1 + 40 * HOUR + DAY, [101, 103]),  # the last one: from the end to the beginning
    ],
)
def test_one_letter_that_is_clear_makes_the_next_one_clear(back: int, sold: list[int]) -> None:
    play = three_in_a_row()
    play.back(LATE, back, 1, TUNIC, bonus=AGILITY)
    assert skus(World(play, catalogue=TWINS)) == [(sku, False) for sku in sold]


def test_as_many_rounds_as_it_takes() -> None:
    """The last tunic came back. So the third letter is about the one before, then the second is
    clear, then the first, though one of its two equal auctions is never sold."""
    play = Play()
    tunic(play, 0, 7)
    tunic(play, HOUR, 8)
    tunic(play, 20 * HOUR, 9, OTHER)
    tunic(play, 40 * HOUR, 10)
    tunic(play, 60 * HOUR, 11, OTHER)
    for hour in (25, 45, 65):
        tunic_sold(play, hour * HOUR)
    slots = [[TUNIC, link(TUNIC, OTHER), 1, "Tunic of Agility"]]
    left = round(30 - (LATE - 84 * HOUR - 1) / DAY, 5)
    play.add(LATE, "letter", what="expired", seen=T0 + LATE, left=left, att=slots)
    world = World(play, catalogue=TWINS)
    assert skus(world) == [(101, False), (103, False), (101, False)]
    assert units_left(world) == {7: 1, 8: 0, 9: 0, 10: 0, 11: 0}


def any_price(play: Play, t: int, auction: int, buyout: int) -> None:
    """A tunic for any price up to its buyout, those with an even number of another item."""
    goods = {"item": TUNIC, "link": link(TUNIC, AGILITY if auction % 2 else OTHER)}
    prices = {"name": "Tunic of Agility", "unit": buyout, "bid": 1}
    play.add(t, "post", qty=1, dur=3, **goods, **prices)
    play.add(t, "post_ok", id=auction, **goods, **prices)


def one_in_every_round(came: int) -> Play:
    """Auctions 6 to 30 have a letter each that pays the whole buyout, the dearest one last. So that
    one is clear, then the letter before it, and so on. The first five would sell for the sixth's
    price too: its letter is never clear."""
    play = Play()
    play.open(0)
    for i in range(1, 31):
        any_price(play, i, i, 1_000 + max(i, 6))
    play.close(31)
    for i in range(6, 31):
        play.sold(LATE, came, 1, 1_000 + i, 0, name="Tunic of Agility")
    return play


def test_after_twenty_rounds_the_rest_is_asked() -> None:
    entries = skus(World(one_in_every_round(5_000), catalogue=TWINS))
    assert [asks for _, asks in entries] == [True] * 3 + [False] * 22  # one more is clear by then


def test_a_letter_whose_auctions_all_go_to_others_in_the_last_round() -> None:
    """Such a row in each of two houses. The first letter does not name its house and fits the two
    auctions that are the last to become clear. Without them only its name is left."""
    play = Play()
    for t, where in ((0, HOME), (100, BOOTY_BAY)):
        play.open(t, **where)
        for i in range(1, 31):
            any_price(play, t + i, t + i, 1_000 + max(i, 6))
        play.close(t + 31)
    play.sold(LATE, 5_000, 1, 1_010, 0, name="Tunic of Agility")
    for house in (FROM_ALLIANCE, FROM_BLACKWATER):
        for i in range(6, 31):
            play.sold(LATE, 5_000, 1, 1_000 + i, 0, name="Tunic of Agility", **house)
    world = World(play, catalogue=TWINS)
    assert [asks for _, asks in skus(world)] == [True] + ([True] * 3 + [False] * 22) * 2
    assert proposed(world)[0].questions[0].id == "sku:tunic of agility:101,103"


def test_the_older_auctions_can_differ_too() -> None:
    """Both of the last 27 hours came back, so the letter is about one of the two before them."""
    play = Play()
    for i, t in enumerate((0, 100, 3 * DAY, 3 * DAY + 100)):
        tunic(play, t, 7 + i, OTHER if i % 2 else AGILITY)
    tunic_sold(play, 3 * DAY + 5_000)
    for i, bonus in enumerate((AGILITY, OTHER)):
        slots = [[TUNIC, link(TUNIC, bonus), 1, "Tunic of Agility"]]
        left = round(30 - (LATE - 4 * DAY - 100 * i - 1) / DAY, 5)
        play.add(LATE, "letter", what="expired", seen=T0 + LATE, left=left, att=slots)
    world = World(play, catalogue=TWINS)
    assert skus(world) == [(None, True)]
    assert units_left(world) == {7: 1, 8: 0, 9: 0, 10: 0}  # one of the first two is not up


def test_letters_that_share_auctions_are_one_group() -> None:
    """Every letter alone leaves something, but all four of them take everything."""
    play = three_in_a_row()
    tunic(play, 60 * HOUR, 10, OTHER)
    tunic_sold(play, 65 * HOUR)
    tunic_sold(play, 66 * HOUR)
    world = World(play, catalogue=TWINS)
    assert skus(world) == [(103, False), (101, False), (103, False), (101, False)]
    tunic(play, 60 * HOUR, 11)
    world.add(play)
    assert skus(world) == [(None, True)] * 4


def test_one_auction_joins_the_letters_of_two_houses() -> None:
    """Of a third one nobody knows the house, so it may be what any of them is about. As long as a
    fourth one is there too, nobody can tell which three were sold."""
    play = Play()
    tunic(play, 0, 7)
    tunic(play, 10, 8, where=BOOTY_BAY)
    tunic(play, 20, 9, OTHER, where=NOWHERE)
    for came, house in ((5_000, FROM_ALLIANCE), (6_000, FROM_ALLIANCE), (7_000, FROM_BLACKWATER)):
        play.sold(LATE, came, 1, 50_000, item=TUNIC, bonus=AGILITY, **house)
    assert skus(World(play, catalogue=TWINS)) == [(103, False), (101, False), (101, False)]
    tunic(play, 30, 10, where=BOOTY_BAY)
    assert skus(World(play, catalogue=TWINS)) == [(None, True)] * 3


def test_letters_that_share_no_auction_do_not_ask_for_each_other() -> None:
    play = Play()
    tunic(play, 10, 7)
    tunic(play, 20, 8, OTHER)
    tunic_sold(play, 8_000)
    tunic_sold(play, 19_000)
    tunic(play, 3 * DAY, 9)
    tunic(play, 3 * DAY + 10, 10, OTHER)
    tunic_sold(play, 3 * DAY + 8_000)
    assert skus(World(play, catalogue=TWINS)) == [(103, False), (101, False), (None, True)]


def test_not_all_of_it_was_sold_when_a_letter_fits_more_than_it_is_compared_with() -> None:
    """250 are up and 201 were sold. The first letter came when there were ten, each of the others
    is compared with 200 of them: as many as were sold, as it seems."""
    play = Play()
    play.open(0)
    for i in range(250):
        goods = {"item": TUNIC, "name": "Tunic of Agility", "unit": 50_000}
        goods["link"] = link(TUNIC, OTHER if i % 2 else AGILITY)
        t = i if i < 10 else 1_000 + i
        play.add(t, "post", qty=1, dur=3, **goods)
        play.add(t, "post_ok", id=i, **goods)
    play.close(1_300)
    for came in (500, *[20_000] * 200):
        tunic_sold(play, came)
    assert skus(World(play, catalogue=TWINS)) == [(None, True)] * 201


def test_an_auction_of_unknown_units_may_hold_more_than_the_letters_take() -> None:
    play = Play()
    up(play, 0, 7, 1, 6)
    play.open(100, **BOOTY_BAY)
    goods = {"item": CLOTH, "link": link(CLOTH), "name": "Cloth", "unit": 6}
    play.add(101, "post_ok", id=8, **goods)
    play.sold(LATE, 5_000, 1, 6, 0)
    play.sold(LATE, 6_000, 1, 6, 0)
    entries = proposed(World(play))
    assert [[q.what for q in p.questions] for p in entries] == [["house"], ["house"]]


def test_an_item_that_the_tool_does_not_know_is_no_choice() -> None:
    play = Play()
    tunic(play, 10, 7)
    tunic(play, 20, 8, OTHER)  # as long as no snapshot has shown it
    letter = tunic_sold(play, 8_000)
    one = replace(CATALOGUE, names={})
    want = Note(
        f"sale:{letter}", "item", "sale", ALDA, T0 + 8_000, None, "Tunic of Agility", 1, 50_000
    )
    assert found(World(play, catalogue=one)) == Found(notes=[want])


def test_a_letter_that_was_left_out_takes_what_the_others_leave() -> None:
    play = Play()
    tunic(play, 10, 7)
    tunic(play, 20, 8, OTHER)
    first = tunic_sold(play, 8_000)
    second = tunic_sold(play, 19_000)
    world = World(play, catalogue=TWINS)
    leave(world, first)
    entries = found(world)
    [entry] = entries.proposals  # nobody can say which one it was: the other is not booked
    assert [q.id for q in entry.questions] == [f"sku:{second}"]
    [closed] = entries.closed
    assert (closed.proposal.rows[0].sku, closed.proposal.questions) == (101, [])


def test_a_letter_of_the_time_before_asks_nothing() -> None:
    play = Play()
    tunic(play, 10, 7)
    tunic(play, 20, 8, OTHER)
    tunic_sold(play, 8_000)
    world = World(play, catalogue=TWINS)
    reading = read(world.source(since=T0 + 8_001), ALDA)
    [entry] = sales(reading, auctions(reading)).proposals
    assert (entry.rows[0].sku, entry.questions) == (103, [])
    reading = read(world.source(since=T0 + 8_000), ALDA)
    [entry] = sales(reading, auctions(reading)).proposals
    assert entry.questions


# --- when it was sold ------------------------------------------------------------------------


def evidence(*plays: Play) -> list[list[str]]:
    return [p.evidence for p in proposed(World(*plays))]


def sold_at_ten(play: Play) -> None:
    """The letter of a sale of the auction 7, ten hours after the beginning."""
    play.sold(LATE, 10 * HOUR, 1, 2_000)


def test_the_notices_until_an_hour_before_the_letter_are_linked() -> None:
    """The letter of goods that stack is written when the mailbox is opened, for all that is paid
    out by then [A13, A14]."""
    play = Play()
    up(play, 0, 7, 20)
    first = play.add(5 * HOUR, "notice", what=4, id=7)
    play.add(9 * HOUR - 10, "notice", what=4, id=8)  # another auction
    play.add(9 * HOUR - 5, "notice", what=2, id=7)  # it was no sale
    play.add(9 * HOUR - 1, "notice", what=4)
    last = play.add(9 * HOUR + 5, "notice", what=4, id=7)
    play.add(9 * HOUR + 6, "notice", what=4, id=7)  # not paid out yet
    play.sold(LATE, 10 * HOUR, 2, 4_000)
    assert evidence(play) == [[first, last]]


@pytest.mark.parametrize(
    ("t", "linked"),
    [(-2 * HOUR, False), (-61, False), (-60, True), (0, True), (5, True), (6, False)],
)
def test_the_letter_of_a_single_piece_has_the_time_of_its_sale(t: int, linked: bool) -> None:
    play = Play()
    tunic(play, 0, 7)
    record = play.add(10 * HOUR + t, "notice", what=4, id=7)
    play.sold(LATE, 10 * HOUR, 1, 50_000, item=TUNIC, bonus=AGILITY, buyout=50_000)
    assert evidence(play) == [[record] if linked else []]


@pytest.mark.parametrize(("t", "linked"), [(30, False), (31, True)])
def test_a_notice_at_the_start_of_a_session_may_be_an_old_one(t: int, linked: bool) -> None:
    before = Play()
    up(before, 0, 7, 20)
    play = Play(8 * HOUR, prev=before)
    record = play.add(8 * HOUR + t, "notice", what=4, id=7)
    sold_at_ten(play)
    assert evidence(before, play) == [[record] if linked else []]


def test_without_a_notice_the_rows_of_that_sale_are_linked() -> None:
    """The time in the row is the one until its letter could come. The list can be old: then a
    second look shows the same sale at another time."""
    play = Play()
    up(play, 0, 7, 20)
    first = play.own(8 * HOUR, 7, 1, 2_000, HOUR + 900, sold=1)
    again = play.own(8 * HOUR + 60, 7, 1, 2_000, HOUR + 960, sold=1)
    play.own(9 * HOUR + 60, 7, 3, 6_000, HOUR - 54, sold=1)  # it is not paid out yet
    play.own(9 * HOUR + 60, 7, 1, 2_000, None, sold=1)  # when it was sold nobody knows
    play.own(9 * HOUR + 60, 7, 16, 2_000, HOUR - 60)  # it is still running
    play.own(9 * HOUR + 60, 8, 1, 2_000, HOUR - 60, sold=1)  # another auction
    sold_at_ten(play)
    assert evidence(play) == [[first, again]]


@pytest.mark.parametrize(("sold", "left"), [(0, HOUR), (1, None)])
def test_a_row_that_tells_no_time_of_a_sale_is_not_linked(sold: int, left: int | None) -> None:
    play = Play()
    up(play, 0, 7, 20)
    play.own(9 * HOUR, 7, 1, 2_000, left, sold=sold)
    sold_at_ten(play)
    assert evidence(play) == [[]]


def test_a_notice_comes_before_a_row() -> None:
    play = Play()
    up(play, 0, 7, 20)
    play.own(9 * HOUR + 60, 7, 1, 2_000, HOUR - 60, sold=1)
    want = play.add(5 * HOUR, "notice", what=4, id=7)
    sold_at_ten(play)
    assert evidence(play) == [[want]]


def test_every_record_shows_one_sale() -> None:
    play = Play()
    up(play, 0, 7, 20)
    first = play.add(9 * HOUR, "notice", what=4, id=7)
    second = play.add(9 * HOUR + 50, "notice", what=4, id=7)
    third = play.own(9 * HOUR + 60, 7, 1, 2_000, HOUR, sold=1)
    for hour in (10, 11, 12, 13):
        play.sold(LATE, hour * HOUR, 1, 2_000)
    assert evidence(play) == [[first], [second], [third], []]


def test_a_record_that_is_linked_already_shows_no_other_sale() -> None:
    play = Play()
    up(play, 0, 7, 20)
    first = play.add(9 * HOUR, "notice", what=4, id=7)
    second = play.add(9 * HOUR + 50, "notice", what=4, id=7)
    play.sold(11 * HOUR, 10 * HOUR, 1, 2_000)
    world = World(play, trades=HELD)
    entry = only(world)
    assert entry.evidence == [first]
    book(world, entry)
    play.sold(LATE, 11 * HOUR, 1, 2_000)
    world.add(play)
    assert only(world).evidence == [second]


def test_the_auction_that_the_game_has_told_of_gave_the_units() -> None:
    play = Play()
    up(play, 0, 7, 20)
    up(play, 100, 8, 20)
    want = play.add(9 * HOUR, "notice", what=4, id=7)
    play.add(9 * HOUR + 900, "notice", what=4, id=8)  # not paid out yet
    sold_at_ten(play)
    assert evidence(play) == [[want]]
    assert units_left(World(play)) == {7: 19, 8: 20}


def test_a_sale_from_before_the_first_look_can_have_a_record() -> None:
    play = Play()
    want = play.add(9 * HOUR, "notice", what=4, id=7)
    play.open(11 * HOUR)
    play.own(11 * HOUR, 7, 12, 2_000, 5 * HOUR)
    sold_at_ten(play)
    assert evidence(play) == [[want]]


def test_a_sale_that_only_the_user_can_tell_has_no_record() -> None:
    """The record would tell which auction it was, and that is what he is asked."""
    play = Play()
    tunic(play, 0, 7)
    tunic(play, 100, 8, OTHER)
    play.add(9 * HOUR, "notice", what=4, id=7)
    tunic_sold(play, 10 * HOUR)
    entry = only(World(play, catalogue=TWINS))
    assert entry.questions
    assert entry.evidence == []


# --- lost deposits: the table of 3.5 ----------------------------------------------------------


def lost(world: World) -> list[tuple[int, int, int | None]]:
    """(units, loss, house) of the lost deposits."""
    rows = [p.rows[0] for p in proposed(world) if p.kind == "lost"]
    return [(row.qty, row.total, row.house) for row in rows]


def reasons(world: World) -> list[str]:
    return [n.reason for n in found(world).notes]


@pytest.mark.parametrize(
    ("paid", "posted", "returned", "loss"),
    [
        (900, 20, 12, 540),
        (17, 7, 3, 7),
        (2_700, 20, 20, 2_700),
        (5, 2, 1, 2),  # the half copper belongs to what was sold
    ],
)
def test_the_share_of_the_deposit_that_is_lost(
    paid: int, posted: int, returned: int, loss: int
) -> None:
    play = Play()
    up(play, 5, 7, posted, dep=paid)
    if sold := posted - returned:
        play.sold(5_000, 4_000, sold, sold * 2_000)
    letter = play.back(DAY + 100, DAY + 6, returned)
    world = World(play)
    [entry] = [p for p in found(world).proposals if p.kind == "lost"]
    assert entry == Proposal(
        key=f"lost:{letter}",
        kind="lost",
        guid=ALDA,
        home=ALLIANCE,
        ts=T0 + DAY + 6,
        place=(T0, play.n, 0, "AAAA0001"),
        rows=[Row(T0 + DAY + 6, ALLIANCE, CLOTH, "deposit_lost", returned, loss)],
        records=[letter],
        seen=T0 + DAY + 100,
    )
    assert units_left(world) == {7: 0}


@pytest.mark.parametrize("seen", [False, True])
def test_without_its_posting_the_deposit_is_not_known(seen: bool) -> None:
    play = Play()
    play.open(0)
    if seen:  # running before the addon was installed
        play.own(2, 7, 5, 2_000, 398)
    letter = play.back(500, 400, 5)
    want = Note(f"lost:{letter}", "deposit", "lost", ALDA, T0 + 400, CLOTH, "Cloth", 5, 0)
    world = World(play)
    assert found(world) == Found(notes=[want])
    assert units_left(world) == ({7: 0} if seen else {})


@pytest.mark.parametrize("what", ["expired", "cancelled"])
def test_goods_that_came_back_early(what: str) -> None:
    """20 cloth posted on Tuesday at 19:00 come back on Wednesday at 05:00, at the maintenance. An
    older posting was never settled."""
    play = Play(-3 * DAY)
    up(play, -3 * DAY, 6, 20, dep=300)
    up(play, DAY, 7, 20, dep=900)
    play.back(LATE, DAY + 10 * HOUR, 20, what=what)
    assert lost(World(play)) == [(20, 900, ALLIANCE)]


# --- which auction came back -------------------------------------------------------------------


def test_two_that_the_player_took_back() -> None:
    play = Play()
    up(play, 0, 1, item=BAG, dep=50)
    up(play, 30, 2, item=BAG, dep=60)
    for t, auction in ((100, 2), (200, 1)):
        play.add(t - 1, "cancel", id=auction)
        play.add(t, "gone", id=auction)
        play.back(500, t, 1, BAG, "cancelled")
    assert lost(World(play)) == [(1, 60, ALLIANCE), (1, 50, ALLIANCE)]


def test_a_cancellation_can_cost_more_than_the_deposit() -> None:
    """The game takes gold for it when somebody has bid."""
    play = Play()
    up(play, 0, 1, item=BAG, dep=50)
    up(play, 0, 2, item=BAG, dep=50)
    play.add(100, "cancel", id=1, cost=600)
    play.add(101, "gone", id=1)
    play.back(500, 101, 1, BAG, "cancelled")
    play.add(600, "cancel", id=2, cost=600)  # the server refuses, and the auction runs on
    play.back(LATE, DAY + 1, 1, BAG)
    assert lost(World(play)) == [(1, 650, ALLIANCE), (1, 50, ALLIANCE)]


@pytest.mark.parametrize(("gone", "loss"), [(-121, 50), (-120, 60), (60, 60), (61, 50)])
def test_the_letter_of_a_cancelled_one_comes_when_it_is_gone(gone: int, loss: int) -> None:
    """Else it can be any that was still running, and the one that ends first is the nearest."""
    play = Play()
    up(play, 0, 1, item=BAG, dep=50, dur=2)
    up(play, 0, 2, item=BAG, dep=60)
    play.add(1_000, "cancel", id=2)
    play.add(1_000 + gone, "gone", id=2)
    play.back(5_000, 1_000, 1, BAG, "cancelled")
    assert lost(World(play)) == [(1, loss, ALLIANCE)]


@pytest.mark.parametrize("later", [False, True])
def test_one_that_is_gone_and_was_not_cancelled_was_sold(later: bool) -> None:
    """Or a part of it, when the player cancels the rest later."""
    play = Play()
    up(play, 0, 1, item=BAG, dep=50, dur=2)
    up(play, 0, 2, item=BAG, dep=60)
    play.add(1_000, "gone", id=2)
    if later:
        play.add(1_001, "cancel", id=2)
    play.back(5_000, 1_000, 1, BAG, "cancelled")
    assert lost(World(play)) == [(1, 50, ALLIANCE)]


@pytest.mark.parametrize(("off", "loss"), [(-61, 50), (-60, 30), (60, 30), (61, 50)])
def test_the_letter_of_an_expired_one_comes_when_it_ends(off: int, loss: int) -> None:
    """Else it can be any that was still running, and the units left of the other one fit better."""
    play = Play()
    up(play, 0, 1, 20, dep=50)
    up(play, 0, 2, 40, dep=60, dur=2)  # ends after eight hours
    play.back(LATE, 1 + 8 * HOUR + off, 20)
    assert lost(World(play)) == [(20, loss, ALLIANCE)]


def test_an_expired_one_is_not_one_that_the_player_took_back() -> None:
    play = Play()
    up(play, 0, 1, item=BAG, dep=50, dur=1)  # ends after two hours
    up(play, 60, 2, item=BAG, dep=60, dur=1)
    end = 1 + 2 * HOUR
    play.add(end - 1, "cancel", id=2)
    play.add(end, "gone", id=2)
    play.back(LATE, end, 1, BAG)
    play.back(LATE, end + 1, 1, BAG, "cancelled")
    assert lost(World(play)) == [(1, 50, ALLIANCE), (1, 60, ALLIANCE)]


@pytest.mark.parametrize("sold", [0, 40])
def test_more_than_16_stacks_come_back_in_several_letters(sold: int) -> None:
    play = Play()
    up(play, 5, 7, 400, 50, dep=4_000)
    if sold:
        play.sold(DAY - 100, DAY - 200, sold, 50 * sold)
    rest = 400 - sold - 320
    for came, stacks in ((DAY + 6, 16), (DAY + 7, rest // 20)):
        goods = [(CLOTH, 20)] * stacks
        play.letter(DAY + 60, came, what="expired", name="Cloth", goods=goods)
    assert lost(World(play)) == [(320, 3_200, ALLIANCE), (rest, 10 * rest, ALLIANCE)]


def test_the_second_letter_when_a_sale_took_too_much_from_the_auction() -> None:
    """It was sold from the older one of this price."""
    play = Play()
    up(play, 0, 8, 100, 50)
    up(play, HOUR, 7, 400, 50, dep=4_000)
    play.sold(LATE, 20 * HOUR, 100, 5_000)
    for came, stacks in ((1, 16), (2, 4)):
        goods = [(CLOTH, 20)] * stacks
        play.letter(LATE, 25 * HOUR + came, what="expired", name="Cloth", goods=goods)
    world = World(play)
    assert lost(world) == [(320, 3_200, ALLIANCE), (80, 800, ALLIANCE)]
    assert units_left(world) == {8: 0, 7: 0}


def test_a_letter_with_a_wrong_text_brings_back_what_lies_in_it() -> None:
    play = Play()
    up(play, 5, 7, 20, dep=900)
    text: dict[str, Any] = {"type": "buyer", "what": "won", "count": 1, "bid": 50}
    play.letter(DAY + 100, DAY + 6, name="Leather", goods=[(CLOTH, 20)], **text)
    world = World(play)
    assert [p.kind for p in proposed(world)] == ["lost"]
    assert lost(world) == [(20, 900, ALLIANCE)]


def test_a_letter_with_a_wrong_text_was_cancelled_or_expired() -> None:
    play = Play()
    up(play, 0, 1, item=BAG, dep=50, dur=1)  # ends after two hours
    up(play, 30, 2, item=BAG, dep=60)
    end = 1 + 2 * HOUR
    play.add(end, "cancel", id=2, cost=600)
    play.add(end + 30, "gone", id=2)
    # Its cut would say Blackwater, but that is the cut of another letter.
    text: dict[str, Any] = {"type": "seller", "what": "sold", "name": "Cloth", "bid": 9, "cut": 9}
    play.letter(LATE, end, goods=[(BAG, 1)], **text)
    play.letter(LATE, end + 600, goods=[(BAG, 1)], **text)
    assert lost(World(play)) == [(1, 660, ALLIANCE), (1, 50, ALLIANCE)]


def test_of_several_the_one_with_these_units_left_then_the_nearest() -> None:
    play = Play()
    up(play, 0, 1, 20, dep=100)
    up(play, 100, 2, 20, 3_000, dep=200)
    up(play, 300, 3, 20, 3_000, dep=300)
    play.sold(LATE, 5_000, 8, 16_000)
    play.back(LATE, DAY + 202, 12)  # 99 seconds from the end of the third
    play.back(LATE, DAY + 210, 20)
    play.back(LATE, DAY + 211, 20)
    assert lost(World(play)) == [(12, 60, 111), (20, 300, 111), (20, 200, 111)]


def test_two_that_come_back_at_once_are_told_apart_by_what_was_sold() -> None:
    """The weekly maintenance ends them early [A5]. The letter of the sale is written when the
    player opens the mailbox, after those that bring the goods back [A13]."""
    play = Play()
    up(play, 0, 1, 20, 2_000, dep=100)
    up(play, 100, 2, 20, 2_100, dep=200)
    play.back(LATE, 6 * HOUR, 20)
    play.back(LATE, 6 * HOUR, 12)
    play.sold(LATE, 20 * HOUR, 8, 16_000)
    world = World(play)
    assert lost(world) == [(20, 200, ALLIANCE), (12, 60, ALLIANCE)]
    assert units_left(world) == {1: 0, 2: 0}


def test_what_a_returned_auction_lacks_was_sold_from_it() -> None:
    """A newer one of this price still runs: the letter is not about that, although the older one
    was posted more than a day before."""
    play = Play()
    up(play, 0, 1, 20, dep=100)
    play.back(30 * HOUR, 1 + DAY, 12)
    up(play, 25 * HOUR, 2, 20, dep=100)
    play.sold(30 * HOUR, 30 * HOUR, 8, 16_000)
    assert units_left(World(play)) == {1: 0, 2: 20}


def test_one_that_is_over_and_did_not_come_back_was_sold() -> None:
    play = Play()
    up(play, 0, 1, 20, dur=1)  # ends after two hours
    up(play, HOUR, 2, 20)
    play.sold(10 * HOUR, 10 * HOUR, 20, 40_000)
    assert units_left(World(play)) == {1: 0, 2: 20}
    # But it may be the one that came back when several did, and that is not told apart yet.
    play = Play()
    up(play, 0, 1, 20, dur=2, dep=100)
    up(play, HOUR, 2, 25, dep=100)
    play.back(10 * HOUR, 5 * HOUR, 20)
    play.back(10 * HOUR, 5 * HOUR, 5)
    play.sold(10 * HOUR, 10 * HOUR, 20, 40_000)
    world = World(play)
    assert lost(world) == [(20, 100, ALLIANCE), (5, 20, ALLIANCE)]
    assert units_left(world) == {1: 0, 2: 0}


def test_an_auction_that_was_posted_after_the_sale_does_not_hide_an_older_one() -> None:
    """The mailbox was opened after two days: what was posted in the last hour is not paid yet."""
    play = Play()
    up(play, 0, 1, 20)
    up(play, 48 * HOUR, 2, 50)
    play.sold(LATE, 48 * HOUR + 600, 20, 40_000)
    assert units_left(World(play)) == {1: 0, 2: 50}


def test_a_letter_without_a_sender_fits_auctions_of_both_houses() -> None:
    """Its auction is known all the same when the other letters are clear."""
    play = Play()
    up(play, 0, 1, 12, 110, dep=12, dur=3)
    up(play, 10, 2, 21, 110, dep=42)
    up(play, 20, 3, 40, 120, where=BOOTY_BAY, dep=40)
    play.back(LATE, 5 * HOUR, 21)
    play.back(LATE, 5 * HOUR, 5, **FROM_ALLIANCE)
    play.sold(LATE, 10 * HOUR, 40, 4_800, 720, **FROM_BLACKWATER)
    play.sold(LATE, 10 * HOUR, 7, 770, **FROM_ALLIANCE)
    world = World(play)
    assert lost(world) == [(21, 42, ALLIANCE), (5, 5, ALLIANCE)]
    assert units_left(world) == {1: 0, 2: 0, 3: 0}


def test_of_two_equally_near_the_one_that_was_gone_first() -> None:
    """The letters follow each other as the auctions did, a second or so later."""
    play = Play()
    for auction, dep in ((1, 60), (2, 50), (3, 70)):
        up(play, 10 * auction, auction, item=BAG, dep=dep)
    for gone, auction in ((242, 2), (244, 1), (245, 3)):
        play.add(gone - 1, "cancel", id=auction)
        play.add(gone, "gone", id=auction)
    for came in (243, 244, 246):
        play.back(500, came, 1, BAG, "cancelled")
    assert [loss for _, loss, _ in lost(World(play))] == [50, 60, 70]


def test_an_auction_comes_back_once_and_with_no_more_than_it_had() -> None:
    play = Play()
    up(play, 0, 1, 20, dep=100)
    up(play, 0, 2, 7, dep=200)
    play.back(LATE, DAY, 8)
    play.back(LATE, DAY, 8)
    world = World(play)
    assert lost(world) == [(8, 40, ALLIANCE)]
    assert reasons(world) == ["deposit"]
    assert units_left(world) == {1: 12, 2: 7}


def test_one_that_was_cancelled_comes_back_once() -> None:
    play = Play()
    up(play, 0, 1, item=BAG, dep=50)
    play.add(99, "cancel", id=1)
    play.add(100, "gone", id=1)
    play.back(LATE, 101, 1, BAG, "cancelled")
    play.back(LATE, 102, 1, BAG, "cancelled")
    world = World(play)
    assert lost(world) == [(1, 50, ALLIANCE)]
    assert reasons(world) == ["deposit"]


@pytest.mark.parametrize("hours", [2, 8, 24])
def test_an_auction_that_only_its_id_tells_of(hours: int) -> None:
    """Nobody knows its units, its duration or its deposit. The other one still runs and keeps its
    units."""
    play = Play()
    play.open(0)
    goods = {"item": CLOTH, "link": link(CLOTH), "name": "Cloth", "unit": 2_000}
    play.add(1, "post_ok", id=7, **goods)
    play.close(2)
    up(play, HOUR, 8, 5)
    play.back(LATE, 1 + hours * HOUR, 5)
    world = World(play)
    assert (lost(world), reasons(world)) == ([], ["deposit"])
    assert units_left(world) == {7: 0, 8: 5}


def test_an_auction_ends_when_the_list_says() -> None:
    play = Play()
    play.open(0)
    play.own(2, 7, 20, 2_000, 24 * HOUR)
    up(play, 100, 8, 20, dep=900, dur=1)
    play.back(LATE, 2 + 2 * HOUR, 20)  # two hours after the first look at the other one
    world = World(play)
    assert lost(world) == [(20, 900, ALLIANCE)]
    assert units_left(world) == {7: 20, 8: 0}


@pytest.mark.parametrize(
    ("posted", "came", "known"),
    [
        (0, 10 * HOUR, True),
        (10 * HOUR - 1, 10 * HOUR, True),
        (10 * HOUR, 10 * HOUR, False),  # what came back was put up again at once
        (0, 2 * DAY, False),
    ],
)
def test_only_an_auction_that_was_running_can_end_early(
    posted: int, came: int, known: bool
) -> None:
    play = Play()
    up(play, posted, 7, 20, dep=900)
    play.back(LATE, came, 20)
    assert lost(World(play)) == [(20, 900, ALLIANCE)] * known


@pytest.mark.parametrize(("late", "known"), [(600, True), (601, False)])
@pytest.mark.parametrize("what", ["expired", "cancelled"])
def test_an_auction_that_ended_long_before_is_settled(what: str, late: int, known: bool) -> None:
    play = Play()
    up(play, 0, 7, 20, dep=900)
    play.back(LATE, 1 + DAY + late, 20, what=what)
    assert lost(World(play)) == [(20, 900, ALLIANCE)] * known


def test_a_sale_was_made_an_hour_before_its_letter() -> None:
    """So the rest of that auction came back before the letter with the money did."""
    play = Play()
    up(play, 0, 1, 20, 3_000, dep=200)
    up(play, 100, 2, 20, dep=100)
    play.sold(LATE, 10 * HOUR + 1, 8, 16_000)
    play.back(LATE, 9 * HOUR + 2, 12)
    play.back(LATE, 9 * HOUR + 2, 20)
    assert lost(World(play)) == [(12, 60, ALLIANCE), (20, 200, ALLIANCE)]


@pytest.mark.parametrize(("gold", "notes"), [(6_500, []), (0, ["not_loaded"])])
def test_a_letter_that_only_brings_back_a_bid(gold: int, notes: list[str]) -> None:
    """Somebody else cancelled an auction on which the player had bid."""
    play = Play()
    up(play, 0, 7, item=BAG, dep=50)
    play.letter(5_000, 4_000, what="cancelled", name="Bag", gold=gold)
    world = World(play)
    assert (lost(world), reasons(world), units_left(world)) == ([], notes, {7: 1})


def test_an_auction_that_was_seen_running_after_the_letter_did_not_come_back() -> None:
    play = Play()
    up(play, 0, 7, 20, dep=900, dur=1)
    play.open(10 * HOUR)
    play.own(10 * HOUR, 8, 20, 2_000, HOUR)
    play.back(LATE, 10 * HOUR - 1, 20)
    play.back(LATE, 10 * HOUR, 20)
    assert units_left(World(play)) == {7: 20, 8: 0}


@pytest.mark.parametrize(("units", "loss"), [(8, 540), (1, 855)])
def test_units_that_a_sale_took_from_it_were_sold_from_the_next_one(units: int, loss: int) -> None:
    play = Play()
    up(play, 0, 7, 20, dep=900)
    up(play, 1_000, 8, 20, dep=900)
    play.sold(LATE, 5_000, units, 2_000 * units)  # from the oldest one, as it seems
    play.back(LATE, 1 + DAY, 20)
    world = World(play)
    assert lost(world) == [(20, 900, ALLIANCE)]
    assert units_left(world) == {7: 0, 8: 20 - units}
    play.back(LATE, 1_001 + DAY, 20 - units)
    world.add(play)
    assert lost(world) == [(20, 900, ALLIANCE), (20 - units, loss, ALLIANCE)]


def test_not_from_auctions_of_another_price_house_item_or_time() -> None:
    play = Play()
    up(play, 0, 7, 20)
    up(play, 1_000, 8, 20, 1_999)
    up(play, 2_000, 9, 20, where=BOOTY_BAY)
    up(play, 3_000, 10, 20, item=LEATHER)
    up(play, 4_000, 11, 20, bid=1_000)
    up(play, DAY + 1, 12, 20)
    play.sold(LATE, 50, 8, 16_000)
    play.back(LATE, 1 + DAY, 20)
    left = units_left(World(play))
    assert left == {7: 0, 8: 20, 9: 20, 10: 20, 11: 20, 12: 20}


def test_two_items_that_the_tool_does_not_know_are_two_items() -> None:
    play = Play()
    play.open(0)
    for auction, item in ((7, 777), (8, 778)):
        goods = {"item": item, "link": link(item), "name": "Strange thing", "unit": 500}
        play.add(5, "post", com=1, qty=20, dur=3, **goods)
        play.add(6, "post_ok", id=auction, **goods)
    slots = [[778, link(778), 20, "Strange thing"]]
    left = round(30 - (LATE - DAY - 6) / DAY, 5)
    play.add(LATE, "letter", what="expired", seen=T0 + LATE, left=left, att=slots)
    assert units_left(World(play)) == {7: 20, 8: 0}


# --- what the letter brings, and from where ------------------------------------------------------


def test_the_units_of_all_slots_come_back() -> None:
    play = Play()
    up(play, 0, 7, 20, dep=900)
    goods = [(CLOTH, 7), (CLOTH, 5)]
    play.letter(LATE, 1 + DAY, what="expired", name="Cloth", goods=goods)
    assert lost(World(play)) == [(12, 540, ALLIANCE)]


@pytest.mark.parametrize(
    ("slots", "sku", "units"),
    [
        ([], None, 0),
        ([[CLOTH, link(CLOTH), None, "Cloth"]], CLOTH, 0),
        ([[None, "no link", 20, "Cloth"]], None, 20),
        ([[TUNIC, None, 20, "Cloth"]], None, 20),  # nobody can tell the variant
    ],
)
def test_a_letter_taken_before_its_goods_had_loaded_is_listed(
    slots: list[list[Any]], sku: int | None, units: int
) -> None:
    play = Play()
    up(play, 0, 7, 20, dep=900)
    letter = play.letter(LATE, 1 + DAY, what="expired", name="Cloth", part=1)
    play.records[-1] |= {"att": slots}
    world = World(play)
    want = Note(f"lost:{letter}", "not_loaded", "lost", ALDA, T0 + 1 + DAY, sku, "Cloth", units, 0)
    assert found(world) == Found(notes=[want])
    assert units_left(world) == {7: 20}


def test_a_letter_is_booked_when_the_number_of_its_goods_had_loaded() -> None:
    play = Play()
    up(play, 0, 7, 20, dep=900)
    play.letter(LATE, 1 + DAY, what="expired", name="Cloth", part=1)
    play.records[-1] |= {"att": [[CLOTH, None, 20, None]]}
    assert lost(World(play)) == [(20, 900, ALLIANCE)]


def test_what_came_back_without_its_posting_is_called_as_it_is() -> None:
    """Not as the wrong text of its letter calls it. And first the item has to be known."""
    play = Play()
    play.letter(LATE, 100, what="won", type="buyer", name="Leather", goods=[(CLOTH, 5)])
    play.letter(LATE, 200, what="expired", name="Bag", goods=[(UNKNOWN, 5)], inside="Strange thing")
    notes = [(n.reason, n.sku, n.name) for n in found(World(play)).notes]
    assert notes == [("deposit", CLOTH, "Cloth"), ("item", None, "Strange thing")]


@pytest.mark.parametrize(("paid", "units"), [(0, 20), (1, 5)])  # a quarter copper is none
def test_a_loss_of_nothing_is_no_entry(paid: int, units: int) -> None:
    play = Play()
    up(play, 0, 7, 20, dep=paid)
    play.back(LATE, 1 + DAY, units)
    world = World(play)
    assert found(world) == Found()
    assert units_left(world) == {7: 20 - units}


def test_the_sender_tells_the_house_of_a_lost_deposit() -> None:
    play = Play()
    up(play, 0, 7, 20, dep=900)
    up(play, 100, 8, 20, dep=4_500, where=NOWHERE)
    play.back(LATE, 1 + DAY, 20, **FROM_BLACKWATER)
    world = World(play)
    assert lost(world) == [(20, 4_500, BLACKWATER)]
    assert units_left(world) == {7: 20, 8: 0}


def test_a_lost_deposit_whose_house_nobody_knows_is_asked() -> None:
    play = Play()
    visit = play.open(0, **NOWHERE)
    play.post(5, 20, 2_000, CLOTH, [7], dep=900)
    play.back(LATE, 6 + DAY, 20)
    world = World(play)
    entry = only(world)
    choices = (ALLIANCE, BLACKWATER)
    want = Question(f"house:{visit}", "house", choices, "Cloth")
    assert (entry.questions, entry.rows[0].house, entry.name) == ([want], None, None)
    world.asks_house = False
    assert lost(world) == [(20, 900, ALLIANCE)]


# --- what was decided --------------------------------------------------------------------------


def a_sale_and_a_loss() -> tuple[World, str, str]:
    play = Play()
    up(play, 0, 7, 20, dep=900)
    sale = play.sold(LATE, 5_000, 8, 16_000)
    loss = play.back(LATE, 1 + DAY, 12)
    return World(play, trades=HELD), sale, loss


def test_what_is_booked_is_not_proposed_again() -> None:
    world, sale, loss = a_sale_and_a_loss()
    for entry in proposed(world):
        book(world, entry)
    assert world.rows("sell", "deposit_lost") == [
        ("sell", ALLIANCE, CLOTH, 8, 16_000, 800),
        ("deposit_lost", ALLIANCE, CLOTH, 12, 540, 0),
    ]
    assert found(world) == Found()
    assert units_left(world) == {7: 0}
    assert world.decisions == {sale: "booked", loss: "booked"}


def test_what_was_left_out_can_be_put_back() -> None:
    world, sale, loss = a_sale_and_a_loss()
    entries = proposed(world)
    leave(world, sale, loss)
    assert found(world) == Found(closed=[Closed(p, "left") for p in entries])


def test_a_trade_that_the_user_deleted_is_not_proposed_again() -> None:
    world, _, _ = a_sale_and_a_loss()
    entries = proposed(world)
    for entry in entries:
        book(world, entry)
    world.apply(LedgerChange(delete={5, 6}))
    assert found(world) == Found(closed=[Closed(p, "deleted") for p in entries])


def test_two_copies_of_a_letter_are_one_entry_and_get_one_decision() -> None:
    one, two = Play(), Play(HOUR, db=TWO)
    up(one, 0, 7, 20, dep=900)
    sale = one.sold(LATE, 5_000, 8, 16_000)
    loss = one.back(LATE, 1 + DAY, 12)
    world = World(one, trades=HELD)
    others = [two.sold(LATE + 5, 5_003, 8, 16_000), two.back(LATE + 5, 4 + DAY, 12)]
    both = World(one, two)
    assert [p.records for p in proposed(both)] == [[sale, others[0]], [loss, others[1]]]
    assert [p.key for p in proposed(both)] == [f"sale:{sale}", f"lost:{loss}"]
    assert {p.place[0] for p in proposed(both)} == {T0}  # the session of the first computer
    for entry in proposed(world):
        book(world, entry)
    world.add(two)
    assert found(world) == Found(shares=dict(zip(others, [sale, loss], strict=True)))


def test_goods_without_a_sku_can_be_left_out_too() -> None:
    """The item was known when the user left the sale out."""
    play = Play()
    tunic(play, 0, 7, OTHER)
    letter = tunic_sold(play, 5_000)
    world = World(play)
    leave(world, letter)
    [closed] = found(world).closed
    assert (closed.state, closed.proposal.rows[0].sku) == ("left", None)


def test_a_letter_that_was_left_out_keeps_only_its_decided_records() -> None:
    """The copy gets the same decision with the next booking."""
    one, two = Play(), Play(HOUR, db=TWO)
    copy = one.sold(LATE, 5_000, 8, 16_000)
    record = two.sold(LATE + 5, 5_003, 8, 16_000)
    world = World(two)
    leave(world, record)
    world.add(one)
    [closed] = found(world).closed
    entry = closed.proposal
    assert (entry.key, entry.records) == (f"sale:{record}", [record])
    assert entry.place == (T0 + HOUR, 1, 0, TWO)
    assert found(world).shares == {copy: record}


# --- a record that lacks a field, and files made by hand ----------------------------------


def everything() -> Play:
    """An evening with a record of every kind that is read here."""
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, CLOTH, [7], dep=900)
    play.post(9, 1, 9_000, BAG, [8], bid=5_000, dep=30)
    play.own(12, 9, 5, 500, 3 * HOUR, LEATHER)
    play.add(40, "notice", what=4, id=7)
    play.own(60, 7, 3, 6_000, HOUR, sold=1)
    play.add(70, "cancel", id=8)
    play.add(71, "gone", id=8)
    play.close(80)
    play.letter(LATE, 3_000, **PENDING)
    play.sold(LATE, 3_640, 1, 2_000, **FROM_ALLIANCE)
    play.sold(LATE, 3_660, 3, 6_000)
    play.back(LATE, 71, 1, BAG, "cancelled")
    play.back(LATE, 6 + DAY, 16)
    play.letter(LATE, 12 + 3 * HOUR, what="sold", type="seller", name="?", goods=[(LEATHER, 5)])
    return play


def gaps() -> Iterator[tuple[str, str]]:
    """Every field that a record of a sale or of its auction can lack."""
    for kind in ("open", "post", "post_ok", "own", "notice", "letter"):
        for field in KINDS[kind].keys() - set(NEEDED.get(kind, ())):
            yield kind, field


@pytest.mark.parametrize(("kind", "field"), sorted(gaps()))
def test_no_field_has_to_be_there(kind: str, field: str) -> None:
    play = everything()
    before = found(World(play))
    assert len(before.proposals) == 4
    assert [n.reason for n in before.notes] == ["unpaid", "deposit"]
    for r in play.records:
        if r["k"] == kind:
            r.pop(field, None)
    entries = found(World(play))
    letters = [r for r in play.records if r["k"] == "letter"]
    assert len(entries.proposals) + len(entries.notes) <= len(letters)


@pytest.mark.parametrize(
    ("entry", "reasons"),
    [
        (0, ["unpaid", "deposit"]),  # the link names the item too
        (1, ["unpaid", "deposit"]),
        (2, ["not_loaded", "unpaid", "not_loaded", "not_loaded"]),
        (3, ["unpaid", "not_loaded"]),  # nothing shows that the text is a wrong one
    ],
)
def test_no_entry_of_the_goods_in_a_letter_has_to_be_there(entry: int, reasons: list[str]) -> None:
    play = everything()
    for r in play.records:
        for slot in r.get("att", ()):
            slot[entry] = None
    assert [n.reason for n in found(World(play)).notes] == reasons


def quick(play: Play, *, limit: float = 20, catalogue: Catalogue = CATALOGUE) -> Found:
    """Reads a large file, which must not take longer than this. Without the bounds each of them
    takes minutes."""
    world = World(catalogue=catalogue)
    records = play.records
    for start in range(0, len(records), 5_000):  # a part of a saved file holds no more
        play.records = records[start : start + 5_000]
        world.add(play)
    source = world.source()
    begin = time.perf_counter()
    reading = read(source, ALDA)
    entries = sales(reading, auctions(reading))
    assert time.perf_counter() - begin < limit
    return entries


def test_many_sales_that_no_rule_can_tell_apart() -> None:
    play = Play()
    for t, where in enumerate((HOME, BOOTY_BAY)):
        play.open(t * 10, **where)
        play.post(t * 10, 5_000, 10, BAG, range(t * 5_000, t * 5_000 + 5_000))
        play.close(t * 10 + 1)
    for _ in range(9_999):
        play.sold(LATE, 5_000, 1, 10, 0, BAG)
    entries = quick(play).proposals
    assert len(entries) == 9_999
    assert all(p.questions for p in entries)


def test_sales_that_wait_need_little_memory() -> None:
    """Each of them fits 400 auctions."""
    play = Play()
    for t, where in enumerate((HOME, BOOTY_BAY)):
        play.open(t, **where)
        for i in range(200):
            play.post(t, 1_000, 10, CLOTH, [1_000 * t + i])
        play.close(t)
    for _ in range(4_000):
        play.sold(LATE, 5_000, 1, 10, 0)
    reading = read(World(play).source(), ALDA)
    own = auctions(reading)
    tracemalloc.start()
    entries = sales(reading, own).proposals
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert peak < 20_000_000
    assert len(entries) == 4_000
    assert all(p.questions for p in entries)


def test_many_sales_of_two_items_with_one_name() -> None:
    """Each of them fits more auctions than it is compared with, so it asks."""
    play = Play()
    play.open(0)
    for i in range(10_000):
        goods = {"item": TUNIC, "name": "Tunic of Agility", "unit": 50_000}
        goods["link"] = link(TUNIC, OTHER if i % 2 else AGILITY)
        play.add(i, "post", qty=1, dur=3, **goods)
        play.add(i, "post_ok", id=i, **goods)
    play.close(10_000)
    for _ in range(9_999):
        tunic_sold(play, 20_000)
    entries = quick(play, catalogue=TWINS).proposals
    assert len(entries) == 9_999
    assert all(p.questions for p in entries)


def test_many_letters_that_wait_while_others_become_clear() -> None:
    play = one_in_every_round(5_000)
    play.open(200)
    for i in range(170):
        any_price(play, 200 + i, 1_000 + i, 1_000)
    play.close(400)
    for _ in range(15_000):
        play.sold(LATE, 6_000, 1, 900, 0, name="Tunic of Agility")
    assert len(quick(play, catalogue=TWINS).proposals) == 15_025


def test_many_letters_that_bring_back_what_no_auction_had() -> None:
    play = Play()
    play.open(0)
    play.post(0, 20_000, 10, BAG, range(20_000))
    play.close(1)
    for _ in range(20_000):
        play.back(LATE, 5_000, 2, BAG)
    assert len(quick(play).notes) == 20_000


def test_many_auctions_that_come_back_at_once() -> None:
    play = Play()
    play.open(0)
    play.post(0, 20_000, 10, BAG, range(20_000), dep=5)
    play.close(1)
    for _ in range(20_000):
        play.back(LATE, 1 + DAY, 1, BAG)
    assert len(quick(play).proposals) == 20_000


@pytest.mark.parametrize(("came", "rows"), [(3_000, 0), (5_000, 25_000)])
def test_one_auction_that_is_sold_unit_by_unit(came: int, rows: int) -> None:
    play = Play()
    play.open(0)
    play.post(0, 25_000, 10, CLOTH, [7])
    for t in range(25_000):
        play.own(1_000 + t // 500, 7, 1, 10, HOUR, sold=1)
    play.close(5_000)
    for _ in range(25_000):
        play.sold(LATE, came, 1, 10, 0)
    entries = quick(play).proposals
    # The rows tell of sales from the first second on; what a letter does not pay for has none.
    assert len({record for p in entries for record in p.evidence}) == rows
