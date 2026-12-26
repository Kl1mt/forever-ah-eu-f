"""P18: crafts, from the records of the addon to entries (spec 13 section 3.6)."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import pytest

from fah.addon.chunks import KINDS, NEEDED
from fah.addon.crafts import casts, crafts
from fah.addon.model import DAY, Decision, Found, LedgerChange, NewRow, Proposal, Tie
from tests.addon.records import (
    AGILITY,
    ALDA,
    BAG,
    BOLT,
    CLOTH,
    HEALING,
    LEATHER,
    ORK,
    SCALE,
    STEW,
    SWORD,
    T0,
    THREAD,
    TUNIC,
    Play,
    World,
    link,
    trade,
)

BOLTS, BAGS, KITS, SUITS = 100, 200, 300, 400  # recipes by their spell
UNKNOWN = 777  # an item the tool has never seen

Rows = list[tuple[str, int | None, int]]  # (side, sku, units)
BOTH_ORDERS = pytest.mark.parametrize("first", [False, True], ids=["cast first", "made first"])


def read(*plays: Play, guid: str = ALDA) -> Found:
    reading = World(*plays).reading(guid)
    return crafts(reading, casts(reading))


def entries(found: Found) -> list[Rows]:
    return [[(r.side, r.sku, r.qty) for r in p.rows] for p in found.proposals]


def listed(found: Found) -> Rows:
    """(reason, product, units made) of what is not booked."""
    return [(n.reason, n.sku, n.qty) for n in found.notes]


def bag(cloth: int, bags: int) -> Rows:
    return [("craft_in", CLOTH, cloth), ("craft_out", BAG, bags)]


def make_bags(play: Play, *yields: int, t: int = 5, first: bool = False) -> list[str]:
    """Crafts of a bag from four cloth, three seconds each. The recipe is recorded once."""
    if not any(r["k"] == "recipe" and r["spell"] == BAGS for r in play.records):
        play.recipe(t - 5, BAGS, BAG, 1, [(CLOTH, 4)])
    return [play.cast(t + 3 * i, BAGS, n, BAG, first=first) for i, n in enumerate(yields)]


def book(world: World, p: Proposal) -> None:
    ties = tuple(Tie(r) for r in p.records)
    rows = [NewRow(r, p.key, "", ties) for r in p.rows]
    world.apply(LedgerChange(rows=rows, decisions=dict.fromkeys(p.records, "booked")))


# --- the table of 3.6 ---------------------------------------------------------------------


def two_from_each(play: Play, first: bool) -> None:
    play.recipe(0, KITS, SCALE, 2, [(LEATHER, 5)])
    for t in (3, 6, 9):  # a fourth one was broken off: it left no record
        play.cast(t, KITS, 2, SCALE, first=first)


def three_in_a_row(play: Play, first: bool) -> None:
    play.recipe(0, BOLTS, BOLT, 1, [(CLOTH, 2)])
    play.recipe(0, BAGS, BAG, 1, [(BOLT, 3), (THREAD, 1)])
    for i, (spell, item) in enumerate([(BOLTS, BOLT)] * 3 + [(BAGS, BAG), (BOLTS, BOLT)]):
        play.cast(3 + 3 * i, spell, 1, item, first=first)


def changing_yields(play: Play, first: bool) -> None:
    make_bags(play, 3, 1, 1, first=first)


def reward_of_a_first_craft(play: Play, first: bool) -> None:
    make_bags(play, 1, first=first)
    play.add(5, "made", item=STEW, link=link(STEW), qty=1, extra=1)
    make_bags(play, 1, 1, t=8, first=first)


def another_item(play: Play, first: bool) -> None:
    make_bags(play, 1, first=first)
    play.cast(9, BAGS, 1, STEW, first=first)
    make_bags(play, 1, t=13, first=first)


def enchantment(play: Play, first: bool) -> None:
    play.recipe(0, BAGS, None, None, [(SCALE, 2)])
    enchanted = {"item": SWORD, "link": link(SWORD), "qty": 1, "ench": 1}
    if first:
        play.add(5, "made", **enchanted)
    play.cast(5, BAGS)
    if not first:
        play.add(5, "made", **enchanted)


def hidden_reagent(play: Play, first: bool) -> None:
    play.add(0, "recipe", spell=BAGS, item=BAG, makes=1, need=[[LEATHER, 5], [None, 1]])
    play.cast(5, BAGS, 1, BAG, first=first)


@BOTH_ORDERS
@pytest.mark.parametrize(
    ("write", "booked", "not_booked"),
    [
        pytest.param(
            two_from_each,
            [[("craft_in", LEATHER, 15), ("craft_out", SCALE, 6)]],
            [],
            id="made 2, 2, 2: 15 leather in, 6 out",
        ),
        pytest.param(
            three_in_a_row,
            [
                [("craft_in", CLOTH, 6), ("craft_out", BOLT, 3)],
                [("craft_in", BOLT, 3), ("craft_in", THREAD, 1), ("craft_out", BAG, 1)],
                [("craft_in", CLOTH, 2), ("craft_out", BOLT, 1)],
            ],
            [],
            id="bolt, bolt, bolt, bag, bolt: 3 entries",
        ),
        pytest.param(changing_yields, [bag(12, 5)], [], id="made 3, 1, 1: 5 out"),
        pytest.param(
            reward_of_a_first_craft, [bag(12, 3)], [], id="another item with extra beside: 3 out"
        ),
        pytest.param(
            another_item,
            [bag(8, 2)],
            [("other_product", STEW, 1)],
            id="the second made names another item: an entry of 2, the second is listed",
        ),
        pytest.param(
            enchantment, [], [("no_product", None, 0)], id="made with ench: listed, no product"
        ),
        pytest.param(hidden_reagent, [], [("hidden", BAG, 1)], id="a null in need: listed, hidden"),
    ],
)
def test_the_table_with_made_after_its_cast_and_before_it(
    write: Callable[[Play, bool], None], booked: list[Rows], not_booked: Rows, first: bool
) -> None:
    play = Play()
    write(play, first)
    found = read(play)
    assert (entries(found), listed(found)) == (booked, not_booked)


def test_without_a_product_record_the_recipe_says_what_it_makes() -> None:
    play = Play()
    play.recipe(0, BAGS, BAG, 1, [(CLOTH, 4)])
    for t in (3, 6, 9):
        play.cast(t, BAGS)
    assert entries(read(play)) == [bag(12, 3)]


@BOTH_ORDERS
def test_two_more_a_minute_after_a_booking_are_an_entry_of_their_own(first: bool) -> None:
    play = Play()
    make_bags(play, 1, 1, 1, first=first)
    world = World(play, trades=[trade(1, -60, "buy", 40, 400)])
    reading = world.reading()
    book(world, crafts(reading, casts(reading)).proposals[0])
    later = make_bags(play, 1, 1, t=71, first=first)
    world.add(play)
    reading = world.reading()
    found = crafts(reading, casts(reading))
    assert entries(found) == [bag(8, 2)]
    assert found.proposals[0].records == later
    assert found.closed == []


@BOTH_ORDERS
def test_a_craft_that_ends_after_a_reload_takes_the_recipe_of_the_session_before(
    first: bool,
) -> None:
    before = Play()
    before.recipe(0, BAGS, BAG, 1, [(CLOTH, 4)])
    after = Play(60, prev=before)
    after.cast(65, BAGS, 1, BAG, first=first)
    assert entries(read(before, after)) == [bag(4, 1)]


# --- which craft a product belongs to -----------------------------------------------------


@BOTH_ORDERS
def test_quick_crafts_of_two_recipes_keep_their_products(first: bool) -> None:
    play = Play()
    play.recipe(0, BOLTS, BOLT, 1, [(CLOTH, 2)])
    play.recipe(0, BAGS, BAG, 1, [(CLOTH, 4)])
    for i in range(4):  # two in each second
        spell, item, units = (BOLTS, BOLT, 5) if i % 2 else (BAGS, BAG, 1)
        play.cast(5 + i // 2, spell, units, item, first=first)
    one = [bag(4, 1), [("craft_in", CLOTH, 2), ("craft_out", BOLT, 5)]]
    assert entries(read(play)) == [*one, *one]


@pytest.mark.parametrize(("away", "bags"), [(3, 7), (4, 1)], ids=["3 s: its own", "4 s: not"])
@BOTH_ORDERS
def test_a_product_is_at_most_three_seconds_away(first: bool, away: int, bags: int) -> None:
    play = Play()
    play.recipe(0, BAGS, BAG, 1, [(CLOTH, 4)])
    made: dict[str, Any] = {"item": BAG, "link": link(BAG), "qty": 7}
    if first:
        play.add(10 - away, "made", **made)
    play.cast(10, BAGS)
    if not first:
        play.add(10 + away, "made", **made)
    assert entries(read(play)) == [bag(4, bags)]


def test_a_product_belongs_to_the_last_craft_before_it() -> None:
    play = Play()
    play.recipe(0, BAGS, BAG, 1, [(CLOTH, 4)])
    first, second = play.cast(5, BAGS), play.cast(6, BAGS)
    play.add(7, "made", item=BAG, link=link(BAG), qty=3)
    third = play.cast(7, BAGS)
    done = casts(World(play).reading())
    assert [(c.record.id, c.product[2]) for c in done] == [(first, 1), (second, 3), (third, 1)]


def test_a_craft_has_one_product_and_the_next_one_is_nothing() -> None:
    play = Play()
    make_bags(play, 1)
    play.add(6, "made", item=BAG, link=link(BAG), qty=9)
    assert entries(read(play)) == [bag(4, 1)]


@pytest.mark.parametrize("equal", [False, True], ids=["in time", "then in the file"])
def test_a_product_of_no_craft_near_it_goes_to_the_nearest_one(equal: bool) -> None:
    play = Play()
    play.recipe(0, BAGS, BAG, 1, [(CLOTH, 4)])
    play.cast(6 if equal else 5, BAGS)
    if equal:
        play.add(6, "gold", gold=5)
    play.add(7, "made", item=STEW, link=link(STEW), qty=1)
    if not equal:
        play.add(7, "gold", gold=5)
    play.cast(8, BAGS)
    found = read(play)
    assert [c.product[0] for c in casts(World(play).reading())] == [BAG, STEW]
    assert (entries(found), listed(found)) == ([bag(4, 1)], [("other_product", STEW, 1)])


def test_a_product_belongs_to_a_craft_of_its_own_session() -> None:
    one, other = Play(), Play(db="BBBB0001", s=2)
    one.recipe(0, BAGS, BAG, 1, [(CLOTH, 4)])
    one.cast(5, BAGS)
    other.add(5, "made", item=BAG, link=link(BAG), qty=9)
    assert entries(read(one, other)) == [bag(4, 1)]


# --- what an entry says -------------------------------------------------------------------


def test_an_entry_stands_at_the_time_and_place_of_its_last_craft() -> None:
    play = Play()
    records = make_bags(play, 1, 1, 1)
    (p,) = read(play).proposals
    assert (p.kind, p.key, p.records) == ("craft", f"craft:{records[0]}", records)
    assert (p.ts, p.place) == (T0 + 11, (T0, int(records[-1].rsplit("-")[-1]), 0, "AAAA0001"))
    assert (p.guid, p.home, p.crafts, p.ability) == (ALDA, 111, 3, BAGS + 1000)
    assert {(r.ts, r.house, r.craft, r.strategy, r.total, r.source) for r in p.rows} == {
        (T0 + 11, 111, p.key, "craft", 0, "addon")
    }
    assert p.ticked


def test_the_crafts_of_a_horde_character_belong_to_its_home_house() -> None:
    play = Play(guid=ORK)
    make_bags(play, 1)
    (p,) = read(play, guid=ORK).proposals
    assert (p.home, {r.house for r in p.rows}) == (114, {114})


def test_what_came_back_is_not_used_up() -> None:
    play = Play()
    play.recipe(0, BAGS, BAG, 1, [(THREAD, 2), (LEATHER, 1), (CLOTH, 4)])
    play.cast(5, BAGS, 1, BAG, back=[(CLOTH, 1), (LEATHER, 1)])
    play.cast(8, BAGS, 1, BAG, back=[(LEATHER, 1)])
    # in the order of the items, and no row for the leather: all of it came back
    rows = [("craft_in", CLOTH, 7), ("craft_in", THREAD, 4), ("craft_out", BAG, 2)]
    assert entries(read(play)) == [rows]


def test_goods_of_one_item_that_differ_in_their_bonus_ids_are_two_entries() -> None:
    play = Play()
    play.recipe(0, SUITS, TUNIC, 1, [(CLOTH, 4)])
    for i, bonus in enumerate((AGILITY, HEALING, AGILITY)):
        play.cast(5 + 3 * i, SUITS)
        play.add(5 + 3 * i, "made", item=TUNIC, link=link(TUNIC, bonus), qty=1)
    assert entries(read(play)) == [
        [("craft_in", CLOTH, 8), ("craft_out", 101, 2)],
        [("craft_in", CLOTH, 4), ("craft_out", 102, 1)],
    ]


# --- which crafts are one entry -----------------------------------------------------------

BETWEEN: dict[str, dict[str, Any]] = {
    "gold": {"gold": 5},
    "gone": {"id": 7},
    "notice": {"what": 4},
    "error": {},
    "recipe": {"spell": KITS},
    "made": {"item": STEW, "qty": 1, "extra": 1},
    "open": {},
    "close": {},
    "post": {"item": BAG, "qty": 1},
    "buy": {"item": CLOTH, "qty": 1},
    "letter": {"seen": T0 + 6, "left": 29.5},
    "taken": {"of": "1-1"},
    "shop": {"from": T0 + 6, "after": 0, "rise": 5, "fall": 0, "rows": [[1, None, -1, 5, 0, 0]]},
}


@pytest.mark.parametrize("kind", BETWEEN)
def test_what_may_be_recorded_between_two_crafts_of_an_entry(kind: str) -> None:
    play = Play()
    make_bags(play, 1)
    play.add(12, kind, **BETWEEN[kind])
    make_bags(play, 1, t=15)
    quiet = kind in ("gold", "gone", "notice", "error", "recipe", "made")
    assert entries(read(play)) == ([bag(8, 2)] if quiet else [bag(4, 1), bag(4, 1)])


@pytest.mark.parametrize("after", [Play(60), Play(db="BBBB0001")], ids=["session", "file"])
def test_another_session_begins_a_new_entry(after: Play) -> None:
    before = Play()
    make_bags(before, 1)
    make_bags(after, 1, t=65)
    assert entries(read(before, after)) == [bag(4, 1), bag(4, 1)]


@pytest.mark.parametrize("decision", ["booked", "left"])
def test_crafts_that_are_decided_are_left_out_first(decision: Decision) -> None:
    play = Play()
    play.recipe(0, BOLTS, BOLT, 1, [(CLOTH, 2)])
    first, second, third = make_bags(play, 1, 1, 1)
    bolt = play.cast(13, BOLTS, 1, BOLT)
    (fourth,) = make_bags(play, 1, t=16)
    world = World(play)
    world.decisions = {second: decision, bolt: decision}
    reading = world.reading()
    found = crafts(reading, casts(reading))
    # The bolt ends the entry all the same: it can have used what was made before it.
    assert [p.records for p in found.proposals] == [[first, third], [fourth]]


def test_crafts_of_a_recipe_are_listed_once_for_each_reason() -> None:
    play = Play()
    play.recipe(0, BAGS, BAG, 1, [(CLOTH, 4)])
    for i in range(6):
        t = 5 + 5 * i
        if i % 3 == 0:
            play.cast(t, BAGS, 1, BAG)
        elif i % 3 == 1:
            play.cast(t, BAGS, 1, STEW)
        else:
            play.cast(t, BAGS)
            play.add(t, "made", item=BAG, link=link(BAG), qty=1, back=[[None, 1]])
    found = read(play)
    assert entries(found) == [bag(8, 2)]
    assert listed(found) == [("other_product", STEW, 2), ("hidden", BAG, 2)]


# --- what is listed (3.11) ----------------------------------------------------------------


def test_a_note_says_what_is_known() -> None:
    play = Play()
    play.recipe(0, BAGS, BAG, 1, [(CLOTH, 4), (UNKNOWN, 1)])
    first = play.cast(5, BAGS, 1, BAG)
    play.cast(8, BAGS, 2, BAG)
    (note,) = read(play).notes
    assert (note.key, note.reason, note.kind, note.guid) == (
        f"craft:{first}",
        "item",
        "craft",
        ALDA,
    )
    assert (note.ts, note.sku, note.name, note.qty, note.total) == (T0 + 8, BAG, None, 3, 0)


@pytest.mark.parametrize(
    ("recipe", "made", "reason"),
    [
        pytest.param(None, {"item": BAG, "qty": 1}, "no_reagents", id="no recipe"),
        pytest.param({"item": BAG}, {"item": BAG, "qty": 1}, "no_reagents", id="no need"),
        pytest.param(
            {"item": BAG, "need": []}, {"item": BAG, "qty": 1}, "no_reagents", id="an empty need"
        ),
        pytest.param(
            {"item": BAG, "need": [[CLOTH, 4]]},
            {"item": BAG, "qty": 1, "back": [[CLOTH, 4]]},
            "no_reagents",
            id="everything came back",
        ),
        pytest.param(
            {"item": BAG, "need": [[CLOTH, None]]},
            {"item": STEW, "qty": 1},
            "hidden",
            id="units that the client hides, before another product",
        ),
        pytest.param(
            {"item": BAG, "need": [[CLOTH, 4]]},
            {"item": BAG, "qty": 1, "back": [[None, 1]]},
            "hidden",
            id="a hidden item among what came back",
        ),
        pytest.param(
            {"item": BAG, "need": [[CLOTH, 4]]}, None, "no_product", id="no units to be known"
        ),
        pytest.param(
            {"makes": 1, "need": [[CLOTH, 4]]}, None, "no_product", id="no item to be known"
        ),
        pytest.param(
            {"item": UNKNOWN, "makes": 1, "need": [[CLOTH, 4]]}, None, "item", id="no sku of it"
        ),
    ],
)
def test_each_reason_not_to_book_a_craft(
    recipe: dict[str, Any] | None, made: dict[str, Any] | None, reason: str
) -> None:
    play = Play()
    if recipe is not None:
        play.add(0, "recipe", spell=BAGS, **recipe)
    play.cast(5, BAGS)
    if made is not None:
        play.add(5, "made", **made)
    found = read(play)
    assert (entries(found), [n.reason for n in found.notes]) == ([], [reason])


def test_a_recipe_without_an_item_makes_what_was_recorded() -> None:
    play = Play()
    play.recipe(0, BAGS, None, None, [(CLOTH, 4)])
    make_bags(play, 1, 2)
    assert entries(read(play)) == [bag(8, 3)]


def test_two_products_of_a_recipe_without_an_item_are_not_booked() -> None:
    play = Play()
    play.recipe(0, BAGS, None, None, [(CLOTH, 4)])
    play.cast(5, BAGS, 1, BAG)
    play.cast(8, BAGS, 1, STEW)
    found = read(play)
    assert (entries(found), listed(found)) == ([], [("other_product", None, 2)])


# --- decided crafts without a trade -------------------------------------------------------


def test_crafts_left_out_or_deleted_are_closed_entries() -> None:
    play = Play()
    records = make_bags(play, 1, 1, 1, 1, 1, 1)
    world = World(play)
    left, deleted = records[0::3] + records[1::3], records[2::3]
    world.decisions |= dict.fromkeys(left, "left")
    world.decisions |= dict.fromkeys(deleted, "booked")  # and its trade is gone
    reading = world.reading()
    found = crafts(reading, casts(reading))
    assert (found.proposals, found.notes) == ([], [])
    assert [(c.state, c.proposal.records) for c in found.closed] == [
        ("left", [records[0], records[1], records[3], records[4]]),
        ("deleted", deleted),
    ]
    assert [(r.side, r.sku, r.qty) for r in found.closed[0].proposal.rows] == bag(16, 4)


def test_a_craft_that_was_left_out_and_cannot_be_booked_any_more_is_not_closed() -> None:
    play = Play()
    play.recipe(0, BAGS, BAG, 1, [(CLOTH, 4)])
    world = World(play)
    world.decisions = {play.cast(5, BAGS): "left"}
    play.add(5, "made", item=STEW, link=link(STEW), qty=1)  # it came with a later upload
    world.add(play)
    reading = world.reading()
    assert crafts(reading, casts(reading)) == Found()


def test_a_booked_craft_is_neither_proposed_nor_closed() -> None:
    play = Play()
    make_bags(play, 1)
    world = World(play, trades=[trade(1, -DAY, "buy", 4, 40)])
    reading = world.reading()
    book(world, crafts(reading, casts(reading)).proposals[0])
    reading = world.reading()
    found = crafts(reading, casts(reading))
    assert (found.proposals, found.notes, found.closed) == ([], [], [])


# --- files that nobody has seen yet -------------------------------------------------------


# Two crafts, 4 cloth each. One cloth of the first came back, the second has no product record.
MISSING = {
    ("recipe", "need"): ([], [("no_reagents", BAG, 2)]),
    ("recipe", "item"): ([bag(3, 1)], [("no_product", None, 1)]),
    ("recipe", "makes"): ([bag(3, 1)], [("no_product", BAG, 0)]),
    ("made", "back"): ([bag(8, 2)], []),
}


@pytest.mark.parametrize(
    ("kind", "field"),
    [
        (kind, field)
        for kind in ("recipe", "cast", "made")
        for field in KINDS[kind]
        if field not in NEEDED[kind]
    ],
)
def test_a_field_that_is_missing_stops_nothing(kind: str, field: str) -> None:
    play = Play()
    play.recipe(0, BAGS, BAG, 1, [(CLOTH, 4)])
    play.cast(5, BAGS, 1, BAG, back=[(CLOTH, 1)])
    play.cast(8, BAGS)
    for record in play.records:
        if record["k"] == kind:
            record.pop(field, None)
    found = read(play)
    assert (entries(found), listed(found)) == MISSING.get((kind, field), ([bag(7, 2)], []))


@pytest.mark.parametrize("apart", [0, 10], ids=["in one second", "one after the other"])
def test_thousands_of_crafts_take_no_time(apart: int) -> None:
    play = Play()
    play.recipe(0, BAGS, BAG, 1, [(CLOTH, 4)])
    for i in range(7_000):
        play.cast(5 + apart * i, BAGS, 2, BAG)
    reading = World(play).reading()
    begin = time.perf_counter()
    found = crafts(reading, casts(reading))
    assert time.perf_counter() - begin < 2
    assert entries(found) == [bag(28_000, 14_000)]
