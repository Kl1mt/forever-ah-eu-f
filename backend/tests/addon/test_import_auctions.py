"""P18: own auctions, from the records of the addon (spec 13 section 3.3)."""

from __future__ import annotations

import time
from collections.abc import Iterator
from itertools import permutations
from typing import Any

import pytest

from fah.addon.auctions import auctions, posted
from fah.addon.chunks import KINDS, NEEDED
from fah.addon.letters import read
from fah.addon.model import ALLIANCE, BLACKWATER, DAY, Auction
from tests.addon.records import (
    AGILITY,
    ALDA,
    BAG,
    CLOTH,
    HEALING,
    HOUR,
    LEATHER,
    ORK,
    T0,
    TUNIC,
    Play,
    World,
    called,
    link,
)

UNKNOWN = 777  # an item the tool has never seen


def of(world: World, guid: str = ALDA) -> list[Auction]:
    return auctions(read(world.source(), guid))


def up(*plays: Play) -> list[Auction]:
    return of(World(*plays))


def short(*plays: Play) -> list[tuple[int, int | None, int | None, int | None]]:
    """(id, units, price of one, deposit) of the own auctions, the oldest first."""
    return [(a.id, a.units, a.unit, a.deposit) for a in up(*plays)]


def only(*plays: Play) -> Auction:
    [auction] = up(*plays)
    return auction


def visit(*records: tuple[int, str, dict[str, Any]]) -> Play:
    """These records of a visit to the faction house: time, kind and fields."""
    play = Play()
    play.open(0)
    for t, kind, fields in records:
        play.add(t, kind, **fields)
    return play


def goods(item: int, bonus: str = "") -> dict[str, Any]:
    return {"item": item, "link": link(item, bonus), "name": called(item, bonus)}


def two_quick_posts() -> Play:
    """20 cloth at 2,000 and 10 leather at 500, a second apart."""
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, dep=900)
    play.post(6, 10, 500, LEATHER, dep=7)
    return play


# --- the table ----------------------------------------------------------------------------


def test_two_of_five_pieces_and_a_second_post_after_the_visit() -> None:
    play = Play()
    play.open(0)
    play.post(5, 5, 100_000, BAG, ids=[1, 2], dep=30)
    play.close(9)
    play.open(30)
    play.post(31, 3, 90_000, BAG, ids=[3, 4, 5], dep=20)
    assert short(play) == [
        (1, 1, 100_000, 30),
        (2, 1, 100_000, 30),
        (3, 1, 90_000, 20),
        (4, 1, 90_000, 20),
        (5, 1, 90_000, 20),
    ]


def test_the_price_of_a_sold_row_never_changes_the_posting() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, ids=[7], dep=900)
    play.close(9)
    play.open(4_000)
    play.own(4_002, 7, 8, 16_000, 1_000, sold=1)
    assert short(play) == [(7, 20, 2_000, 900)]


def test_an_auction_without_a_post_is_what_the_list_shows() -> None:
    play = Play()
    play.open(0)
    play.own(2, 9, 12, 514, 3 * HOUR)
    found = only(play)
    assert (found.id, found.units, found.unit, found.deposit) == (9, 12, 514, None)
    assert (found.item, found.sku, found.name) == (CLOTH, CLOTH, "Cloth")
    assert found.end == T0 + 2 + 3 * HOUR
    assert not found.recorded


# --- a post and its ids -------------------------------------------------------------------


def test_what_a_post_tells_about_its_auction() -> None:
    play = Play()
    first = play.open(0, npc=15677, maps=(1434, 1415))  # Booty Bay
    play.post(5, 20, 2_000, ids=[7], dep=4_500, bid=1_800)
    found = only(play)
    assert (found.item, found.link, found.sku, found.name) == (CLOTH, link(CLOTH), CLOTH, "Cloth")
    assert (found.units, found.left, found.unit, found.bid) == (20, 20, 2_000, 1_800)
    assert (found.posted, found.end) == (T0 + 6, T0 + 6 + DAY)  # the answer came at 6
    assert (found.deposit, found.house, found.recorded, found.looked) == (4_500, 117, True, 0)
    assert found.visit is not None and found.visit.id == first


@pytest.mark.parametrize(("dur", "hours"), [(1, 2), (2, 8), (3, 24), (None, 24)])
def test_an_auction_ends_after_2_8_or_24_hours(dur: int | None, hours: int) -> None:
    play = visit((5, "post", {**goods(CLOTH), "com": 1, "qty": 20, "unit": 9, "dur": dur}))
    play.add(7, "post_ok", id=7)
    assert only(play).end == T0 + 7 + hours * HOUR


@pytest.mark.parametrize(
    ("place", "house"),
    [
        ({"npc": 8670, "maps": (1453, 1415)}, ALLIANCE),
        ({"npc": 15677, "maps": (1434, 1415)}, BLACKWATER),
        ({"npc": 99_999, "maps": None}, None),  # an auctioneer nobody knows
    ],
)
def test_an_auction_is_in_the_house_of_its_visit(place: dict[str, Any], house: int | None) -> None:
    play = Play()
    play.open(0, **place)
    play.post(5, 20, 2_000, ids=[7])
    play.own(20, 8, 5, 700, HOUR)
    assert [a.house for a in up(play)] == [house, house]


def test_a_post_outside_of_any_visit_is_an_auction_all_the_same() -> None:
    """The record of the opening was lost."""
    play = Play()
    play.post(5, 20, 2_000, ids=[7], dep=900)
    found = only(play)
    assert (found.visit, found.house, found.units, found.deposit) == (None, None, 20, 900)


def test_the_home_house_of_a_horde_character() -> None:
    play = Play(guid=ORK)
    play.open(0)
    play.post(5, 20, 2_000, ids=[7])
    assert [a.house for a in of(World(play), ORK)] == [114]


def test_a_commodity_gets_one_id_and_pays_its_deposit_once() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, ids=[7, 8], dep=900)
    [first, second] = up(play)
    assert (first.id, first.units, first.deposit) == (7, 20, 900)
    assert (second.id, second.deposit, second.recorded) == (8, None, False)  # past our hook


def test_other_goods_get_an_id_for_each_piece_and_each_pays_the_deposit() -> None:
    play = Play()
    play.open(0)
    play.post(5, 2, 100_000, BAG, ids=[7, 8, 9], dep=30)
    assert [(a.id, a.units, a.deposit, a.recorded) for a in up(play)] == [
        (7, 1, 30, True),
        (8, 1, 30, True),
        (9, 1, None, False),
    ]


@pytest.mark.parametrize(
    ("second", "third", "known"),
    [
        (65, 125, [True, True, True]),  # 60 seconds after the post, then after the id before
        (66, 67, [False, False, False]),
        (65, 126, [True, False, False]),
    ],
)
def test_a_post_waits_a_minute_after_its_last_sign_of_life(
    second: int, third: int, known: list[bool]
) -> None:
    play = visit((5, "post", {**goods(BAG), "qty": 3, "unit": 9, "dep": 1}))
    for number, t in enumerate((second, third, third), 7):
        play.add(t, "post_ok", id=number, **goods(BAG), unit=9)
    assert [a.recorded for a in up(play)] == known


def test_the_second_click_is_a_sign_of_life() -> None:
    clicked = {**goods(CLOTH), "com": 1, "qty": 20, "unit": 9, "dur": 3, "dep": 1}
    play = visit((5, "post", clicked), (6, "post_ask", {}), (60, "post_yes", clicked))
    play.add(120, "post_ok", id=7)
    assert short(play) == [(7, 20, 9, 1)]


def test_the_error_of_a_post_ends_the_oldest_that_misses_ids() -> None:
    play = Play()
    play.open(0)
    play.post(5, 3, 100_000, BAG, ids=[1], dep=30, named=False)  # two of three are missing
    play.add(7, "post_no")
    play.post(8, 2, 90_000, BAG, ids=[2, 3], dep=20, named=False)
    assert [(a.id, a.unit) for a in up(play)] == [(1, 100_000), (2, 90_000), (3, 90_000)]


def test_an_error_does_not_end_a_post_that_has_all_its_ids() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, ids=[7], dep=900)
    play.post(7, 1, 100_000, BAG, dep=30)
    play.add(8, "post_no")
    play.add(19, "post_ok", id=8, **goods(BAG), unit=100_000)
    assert short(play) == [(7, 20, 2_000, 900), (8, 1, 100_000, None)]


def test_an_error_ends_one_post_and_not_the_next() -> None:
    play = Play()
    play.open(0)
    play.post(5, 1, 100_000, BAG, dep=1)
    play.post(6, 1, 90_000, BAG, dep=2)
    play.add(7, "post_no")
    play.add(8, "post_ok", id=7)
    assert short(play) == [(7, 1, 90_000, 2)]
    assert [p.refused for p in posted(read(World(play).source(), ALDA))] == [True, False]


def test_an_error_is_not_about_a_post_that_waits_no_more() -> None:
    play = Play()
    play.open(0)
    play.post(5, 1, 100_000, BAG, dep=1)
    play.post(100, 1, 90_000, BAG, dep=2)
    play.add(101, "post_no")
    play.add(112, "post_ok", id=7, **goods(BAG), unit=90_000)
    assert short(play) == [(7, 1, 90_000, None)]


def test_two_errors_end_two_posts() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, dep=1)
    play.add(6, "post_no")
    play.post(8, 20, 2_000, dep=2)
    play.add(9, "post_no")
    play.post(11, 30, 2_000, ids=[7], dep=3)
    assert short(play) == [(7, 30, 2_000, 3)]


@pytest.mark.parametrize("end", ["close", "post_no"])
@pytest.mark.parametrize(("late", "deposit"), [(0, 900), (10, 900), (11, None)])
def test_the_answer_to_the_last_click_may_come_late(
    end: str, late: int, deposit: int | None
) -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, dep=900)
    play.add(6, end)
    play.add(6 + late, "post_ok", id=7, **goods(CLOTH), unit=2_000)
    found = only(play)
    assert (found.deposit, found.recorded) == (deposit, deposit is not None)


def test_the_first_end_of_a_post_counts() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, dep=900)
    play.add(6, "post_no")
    play.close(12)
    play.add(17, "post_ok", id=7, **goods(CLOTH), unit=2_000)
    assert only(play).recorded is False


@pytest.mark.parametrize(
    "records",
    [
        [(7, "close"), (7, "post_no"), (8, "post_ok")],
        [(7, "close"), (8, "post_ok"), (8, "post_no")],
        [(7, "close"), (8, "post_ok")],
        [(7, "post_no"), (8, "post_ok"), (9, "close")],
    ],
)
def test_the_last_piece_of_a_series_that_was_stopped(records: list[tuple[int, str]]) -> None:
    """Closing the window stops the series, but one piece is on its way."""
    play = Play()
    play.open(0)
    play.post(5, 5, 100_000, BAG, ids=[1, 2], dep=30)
    for t, kind in records:
        play.add(t, kind, **({"id": 3} if kind == "post_ok" else {}))
    assert short(play) == [(1, 1, 100_000, 30), (2, 1, 100_000, 30), (3, 1, 100_000, 30)]


def test_an_answer_that_comes_in_the_next_visit() -> None:
    """The server answers in the order of the clicks."""
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, dep=1)
    play.close(6)
    play.open(8, npc=15677, maps=(1434, 1415))
    play.post(9, 30, 2_000, dep=2)
    for number in (7, 8):
        play.add(10, "post_ok", id=number, **goods(CLOTH), unit=2_000)
    assert [(a.id, a.units, a.deposit, a.house) for a in up(play)] == [
        (7, 20, 1, 111),
        (8, 30, 2, 117),
    ]


def test_a_row_of_the_list_is_no_post() -> None:
    play = Play()
    play.open(0)
    play.own(5, 7, 20, 2_000, 1_000)
    play.post(9, 30, 1_000, dep=900)
    play.add(10, "post_ok", id=8)
    assert short(play) == [(7, 20, 2_000, None), (8, 30, 1_000, 900)]


def test_a_post_that_tells_no_units_is_no_post() -> None:
    play = visit((5, "post", {**goods(CLOTH), "com": 1, "unit": 9, "dep": 1}))
    play.add(6, "post_ok", id=7, **goods(CLOTH), unit=9)
    assert short(play) == [(7, None, 9, None)]


def test_a_new_session_ends_every_post() -> None:
    before = Play()
    before.open(0)
    before.post(5, 20, 2_000, dep=900)
    after = Play(20, prev=before)
    after.open(20)
    after.add(21, "post_ok", id=7, **goods(CLOTH), unit=2_000)
    assert short(before, after) == [(7, None, 2_000, None)]


# --- which post an id goes to -------------------------------------------------------------


def test_an_id_goes_to_the_post_whose_item_and_price_it_names() -> None:
    play = two_quick_posts()
    play.add(7, "post_ok", id=8, **goods(LEATHER), unit=500)
    play.add(8, "post_ok", id=7, **goods(CLOTH), unit=2_000)
    assert [(a.id, a.item, a.units, a.deposit) for a in up(play)] == [
        (8, LEATHER, 10, 7),
        (7, CLOTH, 20, 900),
    ]


@pytest.mark.parametrize(
    ("named", "deposit"),
    [
        ({**goods(LEATHER), "unit": 600}, 3),  # item and price
        ({**goods(LEATHER), "unit": 999}, 2),  # the oldest with this item
        ({**goods(LEATHER)}, 2),
        ({**goods(SCALE := 4), "unit": 600}, None),  # nobody recorded its post
        ({}, 1),
    ],
)
def test_an_id_goes_to_the_oldest_post_that_fits_best(
    named: dict[str, Any], deposit: int | None
) -> None:
    play = Play()
    play.open(0)
    for n, (item, unit) in enumerate([(CLOTH, 2_000), (LEATHER, 500), (LEATHER, 600)], 1):
        play.post(4 + n, 10, unit, item, dep=n)
    play.add(8, "post_ok", id=7, **named)
    assert only(play).deposit == deposit


def test_an_id_that_names_nothing_goes_to_the_oldest_post() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, dep=1)
    play.add(6, "post", com=1, qty=10, unit=500, dep=2)  # goods that nobody could read
    play.add(7, "post_ok", id=7)
    assert short(play) == [(7, 20, 2_000, 1)]


def test_two_posts_of_one_item_and_price_get_their_ids_in_order() -> None:
    play = Play()
    play.open(0)
    play.post(5, 10, 500, dep=1)
    play.post(6, 30, 500, dep=2)
    for t, number in ((7, 8), (8, 9)):
        play.add(t, "post_ok", id=number, **goods(CLOTH), unit=500)
    assert short(play) == [(8, 10, 500, 1), (9, 30, 500, 2)]


def test_two_variants_of_an_item_are_told_apart_by_their_link() -> None:
    play = Play()
    play.open(0)
    play.post(5, 1, 50_000, TUNIC, bonus=AGILITY, dep=1)
    play.post(6, 1, 50_000, TUNIC, bonus=HEALING, dep=2)
    play.add(7, "post_ok", id=8, **goods(TUNIC, HEALING), unit=50_000)
    play.add(8, "post_ok", id=9, item=TUNIC, unit=50_000)  # no link: any tunic
    assert [(a.id, a.sku, a.deposit) for a in up(play)] == [(8, 102, 2), (9, 101, 1)]


def test_a_post_that_was_refused_gets_an_id_last() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, dep=1)
    play.add(10, "refused", code=10)  # five seconds after the first post
    play.post(11, 30, 2_000, ids=[7], dep=2)
    assert short(play) == [(7, 30, 2_000, 2)]


def test_what_else_follows_a_post_does_not_refuse_it() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, dep=1)
    play.add(6, "gold", gold=5)
    play.post(7, 30, 2_000, ids=[7], dep=2)
    assert short(play) == [(7, 20, 2_000, 1)]


def test_a_refused_post_still_gets_an_id_that_fits_no_other() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, dep=1)
    play.add(6, "refused", code=10)  # it was about a search
    play.post(7, 10, 500, LEATHER, dep=2)
    play.add(8, "post_ok", id=7, **goods(CLOTH), unit=2_000)
    play.add(9, "post_ok", id=8)
    play.add(10, "post_ok", id=9)
    assert [(a.id, a.item) for a in up(play)] == [(7, CLOTH), (8, LEATHER)]


def test_an_error_long_after_a_post_is_not_about_it() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, dep=1)
    play.add(11, "refused", code=10)
    play.post(12, 30, 2_000, ids=[7], dep=2)
    assert short(play) == [(7, 20, 2_000, 1)]


def test_an_error_is_not_about_a_post_that_got_an_id() -> None:
    play = Play()
    play.open(0)
    play.post(5, 2, 9, BAG, ids=[1], dep=1)
    play.post(7, 1, 9, BAG, dep=2)
    play.add(8, "refused", code=10)  # so the server did not take the second one
    play.add(9, "post_ok", id=2, **goods(BAG), unit=9)
    assert short(play) == [(1, 1, 9, 1), (2, 1, 9, 1)]


def test_two_errors_are_about_two_posts() -> None:
    play = Play()
    play.open(0)
    for n in (1, 2, 3):
        play.post(4 + n, n, 2_000, dep=n)
    play.add(8, "refused", code=10)
    play.add(8, "refused", code=10)
    play.add(9, "post_ok", id=7, **goods(CLOTH), unit=2_000)
    assert short(play) == [(7, 3, 2_000, 3)]


# --- a post that the game asks about ------------------------------------------------------


def clicks(ask: int, *, yes: int | None, item: int = CLOTH) -> Play:
    """A post at 5, the question at `ask`, the second click at `yes` and an id after it."""
    clicked = {**goods(item), "com": 1, "qty": 20, "unit": 2_000, "dur": 3, "dep": 900}
    records = [(5, "post", clicked), (ask, "post_ask", {})]
    if yes is not None:
        records.append((yes, "post_yes", clicked))
    play = visit(*sorted(records, key=lambda r: r[0]))
    play.add((yes or 30) + 1, "post_ok", id=7)
    return play


@pytest.mark.parametrize("ask", [3, 4, 5, 6, 7])
def test_a_question_and_the_second_click_are_one_post(ask: int) -> None:
    play = clicks(ask, yes=30)
    play.add(32, "post_ok", id=8, **goods(CLOTH), unit=2_000)
    assert [(a.id, a.units, a.deposit) for a in up(play)] == [(7, 20, 900), (8, None, None)]


@pytest.mark.parametrize("ask", [3, 4, 5, 6, 7])
def test_without_the_second_click_nothing_was_posted(ask: int) -> None:
    play = clicks(ask, yes=None)
    play.post(40, 10, 500, dep=1, ids=[8], named=False)
    assert short(play) == [(8, 10, 500, 1)]


@pytest.mark.parametrize("ask", [2, 8])
def test_a_question_more_than_two_seconds_away_is_about_another_post(ask: int) -> None:
    assert short(clicks(ask, yes=None)) == [(7, 20, 2_000, 900)]


def test_a_post_that_was_not_confirmed_ends_with_its_visit() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, dep=900)
    play.add(6, "post_ask")
    play.close(9)
    play.open(20)
    play.post(21, 10, 500, dep=1, ids=[8], named=False)
    assert short(play) == [(8, 10, 500, 1)]


def test_a_question_whose_post_was_not_recorded_ends_with_its_visit() -> None:
    play = Play()
    play.open(0)
    play.add(8, "post_ask")
    play.close(9)
    play.open(10)
    play.post(10, 10, 500, dep=1, ids=[8])
    assert short(play) == [(8, 10, 500, 1)]


def test_a_question_is_about_one_post() -> None:
    play = Play()
    play.open(0)
    play.add(5, "post_ask")
    play.post(5, 20, 2_000, dep=1)
    play.post(6, 10, 500, LEATHER, dep=2, ids=[7], named=False)
    assert short(play) == [(7, 10, 500, 2)]


def test_a_question_is_not_about_a_post_that_got_an_id() -> None:
    play = Play()
    play.open(0)
    play.post(5, 2, 9, BAG, ids=[7], dep=1)
    play.add(7, "post_ask")
    play.post(7, 1, 8, BAG, dep=2)
    play.add(8, "post_ok", id=8)
    play.add(9, "post_ok", id=9)
    assert short(play) == [(7, 1, 9, 1), (8, 1, 9, 1)]


@pytest.mark.parametrize("end", ["post_no", "close"])
def test_a_question_is_not_about_a_post_that_has_ended(end: str) -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 100)
    play.add(6, end)
    play.add(7, "post_ask")  # written before the post that it is about
    play.post(7, 30, 200)
    assert [p.data["qty"] for p in posted(read(World(play).source(), ALDA))] == [20]


def test_the_question_is_about_the_newest_post_without_an_id() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, dep=1)
    play.post(6, 10, 500, LEATHER, dep=2)
    play.add(6, "post_ask")
    play.add(8, "post_ok", id=7)
    play.add(9, "post_ok", id=8)
    assert [(a.id, a.item) for a in up(play)] == [(7, CLOTH)]


def test_a_second_question_does_not_ask_again_about_a_confirmed_post() -> None:
    clicked = {**goods(CLOTH), "com": 1, "qty": 20, "unit": 2_000, "dur": 3, "dep": 900}
    play = visit((5, "post", clicked), (5, "post_ask", {}), (6, "post_yes", clicked))
    play.add(7, "post_ask")  # about the next one, which was not confirmed
    play.post(7, 10, 500, LEATHER, dep=2)
    play.add(8, "post_ok", id=7)
    play.add(9, "post_ok", id=8)
    assert [(a.id, a.item) for a in up(play)] == [(7, CLOTH)]


@pytest.mark.parametrize(
    "other",
    [
        {"qty": 30},
        {"unit": 1_900},
        {"dur": 2},
        {"com": None, **goods(BAG)},
    ],
)
def test_a_second_click_names_the_same_units_price_and_duration(other: dict[str, Any]) -> None:
    clicked = {**goods(CLOTH), "com": 1, "qty": 20, "unit": 2_000, "dur": 3}
    play = Play()
    play.open(0)
    play.add(5, "post", **clicked, dep=1)
    play.add(5, "post_ask")
    play.add(20, "post", **(clicked | other), dep=2)
    play.add(20, "post_ask")
    play.add(25, "post_yes", **clicked, dep=1)
    play.add(26, "post_ok", id=7)
    play.add(27, "post_ok", id=8)
    assert short(play) == [(7, 20, 2_000, 1)]


def test_a_second_click_is_about_the_newest_question() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, dep=1)
    play.add(5, "post_ask")  # the user said no
    play.post(20, 20, 2_000, LEATHER, dep=2)
    play.add(20, "post_ask")
    play.post(25, 20, 2_000, LEATHER, dep=2, ids=[7], kind="post_yes", named=False)
    assert short(play) == [(7, 20, 2_000, 2)]


def test_a_second_click_is_about_a_post_that_waits_for_it() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, dep=1)
    play.add(5, "post_ask")
    play.post(10, 20, 2_000, LEATHER, dep=2)  # without a question
    play.post(25, 20, 2_000, dep=1, kind="post_yes")
    for number in (7, 8):
        play.add(26, "post_ok", id=number)
    assert short(play) == [(7, 20, 2_000, 1), (8, 20, 2_000, 2)]


def test_a_second_click_alone_is_a_post() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, dep=900, ids=[7], kind="post_yes")
    assert short(play) == [(7, 20, 2_000, 900)]


# --- goods that nobody could read at the click --------------------------------------------


def test_the_second_click_names_goods_and_deposit() -> None:
    clicked = {"com": 1, "qty": 20, "unit": 2_000, "dur": 3}
    again = {**clicked, **goods(CLOTH), "dep": 900}
    play = visit((5, "post", clicked), (5, "post_ask", {}), (6, "post_yes", again))
    play.add(7, "post_ok", id=7)
    found = only(play)
    assert (found.item, found.sku, found.name, found.deposit) == (CLOTH, CLOTH, "Cloth", 900)


def test_one_id_names_the_goods_of_the_whole_post() -> None:
    play = visit((5, "post", {"qty": 3, "unit": 9, "dep": 30}))
    play.add(6, "post_ok", id=1)
    play.add(7, "post_ok", id=2, **goods(BAG), unit=9)
    play.add(8, "post_ok", id=3)
    assert [(a.id, a.sku, a.name, a.deposit) for a in up(play)] == [
        (1, BAG, "Bag", 30),
        (2, BAG, "Bag", 30),
        (3, BAG, "Bag", 30),
    ]


def test_the_list_names_the_goods_and_the_post_the_rest() -> None:
    play = visit((5, "post", {"com": 1, "qty": 20, "unit": 2_000, "dep": 900, "dur": 2}))
    play.add(6, "post_ok", id=7)
    play.own(30, 7, 15, 2_000, 7 * HOUR)  # five are sold already
    found = only(play)
    assert (found.item, found.sku, found.name) == (CLOTH, CLOTH, "Cloth")
    assert (found.units, found.deposit, found.end) == (20, 900, T0 + 6 + 8 * HOUR)


@pytest.mark.parametrize("missing", [("link", "name"), ("link",), ("name",)])
@pytest.mark.parametrize("teller", ["post_yes", "post_ok", "own"])
def test_what_a_post_leaves_out_of_its_goods(teller: str, missing: tuple[str, ...]) -> None:
    """Without the link nobody knows the variant, without the name no letter of a sale fits."""
    named = {**goods(TUNIC, AGILITY), "qty": 1, "unit": 9}
    clicked = {name: value for name, value in named.items() if name not in missing}
    play = visit((5, "post", {**clicked, "dep": 30}), (5, "post_ask", {}))
    play.add(6, "post_yes", **(named if teller == "post_yes" else clicked))
    play.add(7, "post_ok", id=7, **(goods(TUNIC, AGILITY) if teller == "post_ok" else {}))
    if teller == "own":
        play.own(60, 7, 1, 9, DAY - 53, TUNIC, bonus=AGILITY)
    found = only(play)
    assert (found.item, found.link, found.sku) == (TUNIC, link(TUNIC, AGILITY), 101)
    assert (found.name, found.deposit) == ("Tunic of Agility", 30)


def test_what_a_post_names_itself_stays() -> None:
    """The client can speak another language when it shows the list."""
    play = visit((5, "post", {**goods(CLOTH), "com": 1, "qty": 20, "unit": 2_000}))
    play.add(6, "post_ok", id=7)
    again = {**goods(CLOTH), "name": "Stoff"}
    play.add(30, "own", id=7, sold=0, qty=20, price=2_000, **again)
    assert only(play).name == "Cloth"


def test_an_id_of_goods_that_nobody_posted_is_of_no_post() -> None:
    """Another addon can post past our hook [A2]. The post still waits for its own ids."""
    play = visit((5, "post", {"item": TUNIC, "qty": 2, "unit": 9, "dep": 30}))
    play.add(6, "post_ok", id=7, **goods(BAG), unit=9)
    assert [(a.id, a.item, a.deposit, a.recorded) for a in up(play)] == [(7, BAG, None, False)]
    for number in (8, 9):
        play.add(7, "post_ok", id=number)
    assert [(a.id, a.item, a.deposit, a.recorded) for a in up(play)] == [
        (7, BAG, None, False),
        (8, TUNIC, 30, True),
        (9, TUNIC, 30, True),
    ]


def test_goods_that_nothing_names_are_an_auction_all_the_same() -> None:
    play = visit((5, "post", {"com": 1, "qty": 20, "unit": 2_000, "dep": 900}))
    play.add(6, "post_ok", id=7)
    found = only(play)
    assert (found.item, found.sku, found.name, found.deposit) == (None, None, None, 900)


def test_an_item_the_tool_does_not_know_yet() -> None:
    named = {"item": UNKNOWN, "link": link(CLOTH).replace(":1:", ":777:", 1), "name": "New"}
    play = visit((5, "post", {**named, "com": 1, "qty": 20, "unit": 2_000, "dep": 900}))
    play.add(6, "post_ok", id=7, **named, unit=2_000)
    found = only(play)
    assert (found.item, found.sku, found.name, found.units) == (UNKNOWN, None, "New", 20)


# --- the list of the own auctions ---------------------------------------------------------


def test_the_list_puts_mixed_up_ids_right() -> None:
    play = two_quick_posts()
    play.add(7, "post_ok", id=8)
    play.add(8, "post_ok", id=7)
    play.own(9, 8, 10, 500, DAY, LEATHER)
    play.own(9, 7, 20, 2_000, DAY)
    assert [(a.id, a.item, a.units, a.unit, a.deposit, a.end) for a in up(play)] == [
        (8, LEATHER, 10, 500, 7, T0 + 7 + DAY),
        (7, CLOTH, 20, 2_000, 900, T0 + 8 + DAY),
    ]


def test_two_mixed_up_ids_change_places() -> None:
    """One of them was sold before the player saw the list."""
    play = two_quick_posts()
    play.add(7, "post_ok", id=8)
    play.add(8, "post_ok", id=7)
    play.own(9, 8, 10, 500, DAY, LEATHER)
    assert short(play) == [(8, 10, 500, 7), (7, 20, 2_000, 900)]


def test_an_id_with_a_name_puts_the_one_before_it_right() -> None:
    play = two_quick_posts()
    play.add(7, "post_ok", id=8)
    play.add(8, "post_ok", id=7, **goods(CLOTH), unit=2_000)
    assert short(play) == [(8, 10, 500, 7), (7, 20, 2_000, 900)]


def test_however_the_ids_are_mixed_up_the_list_needs_all_but_one() -> None:
    rows = [(1, 1, 9, BAG), (2, 1, 9, BAG), (3, 20, 2_000, CLOTH), (4, 10, 500, LEATHER)]
    for order in permutations((1, 2, 3, 4)):
        for sold in order:
            play = Play()
            play.open(0)
            play.post(5, 2, 9, BAG, dep=1)
            play.post(6, 20, 2_000, dep=2)
            play.post(7, 10, 500, LEATHER, dep=3)
            for t, number in enumerate(order, 8):
                play.add(t, "post_ok", id=number)
            for number, units, unit, item in rows:
                if number != sold:
                    play.own(20, number, units, unit, DAY, item)
            true = [(1, 1, 9, 1), (2, 1, 9, 1), (3, 20, 2_000, 2), (4, 10, 500, 3)]
            assert sorted(short(play)) == true, (order, sold)


def test_another_price_of_the_same_item_is_another_post() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, dep=1, dur=3)
    play.post(6, 30, 1_900, dep=2, dur=1)
    play.add(7, "post_ok", id=8)
    play.own(9, 8, 30, 1_900, 2 * HOUR)
    found = only(play)
    assert (found.units, found.unit, found.deposit) == (30, 1_900, 2)
    assert found.end == T0 + 7 + 2 * HOUR


def test_another_variant_is_another_post() -> None:
    play = Play()
    play.open(0)
    play.post(5, 1, 50_000, TUNIC, bonus=AGILITY, dep=1)
    play.post(6, 1, 50_000, TUNIC, bonus=HEALING, dep=2)
    play.add(7, "post_ok", id=8)
    play.own(9, 8, 1, 50_000, DAY, TUNIC, bonus=HEALING)
    found = only(play)
    assert (found.sku, found.name, found.deposit) == (102, "Tunic of Healing", 2)


@pytest.mark.parametrize(
    ("times", "deposit"),
    [
        ((10, 30), 2),  # 40 and 20 seconds before the id at 50
        ((45, 95), 1),  # 5 seconds before it and 45 after it
        ((20, 52), 2),  # 30 seconds before it and 2 after it
    ],
)
def test_a_mixed_up_id_goes_to_the_nearest_post(times: tuple[int, int], deposit: int) -> None:
    records: list[tuple[int, str, dict[str, Any]]] = [
        (t, "post", {**goods(LEATHER), "com": 1, "qty": n, "unit": 500, "dep": n})
        for n, t in enumerate(times, 1)
    ]
    cloth = {**goods(CLOTH), "com": 1, "qty": 20, "unit": 2_000, "dep": 900}
    records += [(49, "post", cloth), (50, "post_ok", {"id": 8, **goods(CLOTH), "unit": 2_000})]
    play = visit(*sorted(records, key=lambda r: r[0]))
    play.own(200, 8, 1, 500, DAY, LEATHER)
    assert [a.deposit for a in up(play) if a.id == 8] == [deposit]


@pytest.mark.parametrize(("away", "deposit"), [(-61, None), (-60, 7), (60, 7), (61, None)])
def test_a_mixed_up_id_is_at_most_a_minute_from_its_post(away: int, deposit: int | None) -> None:
    cloth = {**goods(CLOTH), "com": 1, "qty": 20, "unit": 2_000, "dep": 900}
    leather = {**goods(LEATHER), "com": 1, "qty": 10, "unit": 500, "dep": 7}
    records: list[tuple[int, str, dict[str, Any]]] = [
        (99, "post", cloth),
        (100, "post_ok", {"id": 8, **goods(CLOTH), "unit": 2_000}),
        (100 + away, "post", leather),
    ]
    play = visit(*sorted(records, key=lambda r: r[0]))
    play.own(200, 8, 10, 500, DAY, LEATHER)
    assert short(play) == [(8, 10, 500, deposit)]


def test_the_nearest_of_151_posts() -> None:
    play = Play()
    play.open(0)
    play.post(5, 2, 9, BAG, ids=[1], dep=1)
    for _ in range(150):
        play.post(7, 1, 9, BAG, dep=2)
    play.add(60, "post_ok", id=2, **goods(BAG), unit=9)  # the second piece of the first post
    play.post(60, 20, 2_000, ids=[3], dep=900)
    play.own(90, 3, 1, 9, DAY, BAG)
    assert short(play)[-1] == (3, 1, 9, 1)


def test_a_mixed_up_id_can_be_of_the_visit_before() -> None:
    """The answer to the last click came after the next post."""
    play = Play()
    play.open(0)
    play.post(5, 10, 500, LEATHER, dep=7)
    play.close(8)
    play.open(20)
    play.post(21, 20, 2_000, ids=[8], dep=900, named=False)
    play.own(30, 8, 10, 500, DAY, LEATHER)
    assert short(play) == [(8, 10, 500, 7)]


def at_the_door(*answers: str) -> Play:
    """The last click of a visit is a post of 3 cloth, and the next visit posts a bag at once. The
    client does not say what its auction is."""
    play = Play()
    play.open(0)
    play.post(5, 3, 225, dep=36)
    play.close(5)
    for kind in answers:
        play.add(6, kind)
    play.open(6)
    play.post(10, 1, 90_000, BAG, dep=900)
    play.add(11, "post_ok", id=7)
    return play


def test_a_refusal_after_the_visit_is_about_its_last_click() -> None:
    assert short(at_the_door("post_no")) == [(7, 1, 90_000, 900)]


@pytest.mark.parametrize("answers", [("post_no",), ()], ids=["refused", "never answered"])
def test_the_list_puts_right_what_the_visit_before_took(answers: tuple[str, ...]) -> None:
    play = at_the_door(*answers)
    play.own(12, 7, 1, 90_000, DAY - 1, BAG)
    assert short(play) == [(7, 1, 90_000, 900)]


def test_the_server_answers_in_the_order_of_the_clicks() -> None:
    """Also when the refusal of the last click comes in the next visit, after its first post."""
    play = Play()
    play.open(0)
    play.post(5, 3, 225, dep=36)
    play.close(5)
    play.open(6)
    play.post(7, 1, 90_000, BAG, dep=900)
    play.add(8, "post_no")
    play.add(8, "post_ok", id=7)
    assert short(play) == [(7, 1, 90_000, 900)]


def test_a_mixed_up_id_does_not_go_to_a_post_that_was_not_confirmed() -> None:
    play = Play()
    play.open(0)
    play.post(5, 10, 500, LEATHER, dep=7)
    play.add(5, "post_ask")
    play.post(6, 20, 2_000, ids=[8], dep=900, named=False)
    play.own(30, 8, 10, 500, DAY, LEATHER)
    assert short(play) == [(8, 10, 500, None)]


def test_without_such_a_post_all_comes_from_the_list() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, ids=[8], dep=900)
    play.own(30, 8, 10, 500, 3 * HOUR, LEATHER)
    found = only(play)
    assert (found.item, found.units, found.unit, found.deposit) == (LEATHER, 10, 500, None)
    assert (found.posted, found.end, found.looked) == (T0 + 6, T0 + 30 + 3 * HOUR, T0 + 30)
    assert not found.recorded


def test_a_row_without_a_link_is_known_by_its_item() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, ids=[7], dep=900)
    play.add(60, "own", id=7, sold=0, item=CLOTH, qty=20, price=2_000)
    assert short(play) == [(7, 20, 2_000, 900)]


def test_a_row_that_names_no_goods_tells_nothing() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, ids=[7], dep=900)
    play.add(60, "own", id=7, sold=0, qty=20, price=500)
    play.add(60, "own", id=8, sold=0, qty=20, price=500)
    assert short(play) == [(7, 20, 2_000, 900)]


def test_the_units_that_are_left_do_not_change_the_posting() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, ids=[7], dep=900)
    play.own(60, 7, 12, 2_000, DAY - 54)
    found = only(play)
    assert (found.units, found.left, found.deposit, found.looked) == (20, 20, 900, 0)


# --- an auction with a starting bid -------------------------------------------------------


def test_a_starting_bid_that_has_risen_is_no_other_auction() -> None:
    play = Play()
    play.open(0)
    play.post(5, 1, None, BAG, ids=[7], bid=8_000, dep=30)
    play.own(60, 7, 1, None, DAY - 54, BAG, bid=9_500)
    found = only(play)
    assert (found.unit, found.bid, found.deposit) == (None, 8_000, 30)


@pytest.mark.parametrize("bid", [8_000, None])  # it may be missing until somebody bids
def test_an_auction_with_bid_and_buyout_in_the_list(bid: int | None) -> None:
    play = Play()
    play.open(0)
    play.post(5, 1, 10_000, BAG, ids=[7], bid=8_000, dep=30)
    play.own(60, 7, 1, 10_000, DAY - 54, BAG, bid=bid)
    found = only(play)
    assert (found.unit, found.bid, found.deposit) == (10_000, 8_000, 30)


def test_a_row_that_tells_no_price_changes_nothing() -> None:
    play = Play()
    play.open(0)
    play.post(5, 1, 10_000, BAG, ids=[7], bid=8_000, dep=30)
    play.own(60, 7, 1, None, DAY - 54, BAG)
    assert short(play) == [(7, 1, 10_000, 30)]


def test_an_auction_with_a_bid_only_is_not_one_with_a_buyout() -> None:
    play = Play()
    play.open(0)
    play.post(5, 1, 10_000, BAG, dep=1)
    play.post(6, 1, None, BAG, bid=8_000, dep=2)
    play.add(7, "post_ok", id=7)
    play.own(60, 7, 1, None, DAY - 53, BAG, bid=8_000)
    found = only(play)
    assert (found.unit, found.bid, found.deposit) == (None, 8_000, 2)


def test_an_auction_without_a_post_that_has_a_bid_only() -> None:
    play = Play()
    play.open(0)
    play.own(60, 7, 1, None, HOUR, BAG, bid=8_000)
    found = only(play)
    assert (found.unit, found.bid, found.units) == (None, 8_000, 1)


def test_a_price_of_nothing_is_no_price() -> None:
    play = Play()
    play.open(0)
    play.post(5, 1, 0, BAG, ids=[7], bid=8_000, dep=30)
    play.post(5, 1, 9_000, BAG, ids=[8], bid=0, dep=30)
    play.own(60, 7, 1, 0, DAY - 54, BAG, bid=8_000)
    play.own(60, 9, 1, 0, DAY - 54, BAG, bid=0)
    assert [(a.id, a.unit, a.bid, a.deposit) for a in up(play)] == [
        (7, None, 8_000, 30),
        (8, 9_000, None, 30),
        (9, None, None, None),
    ]


# --- an auction without a post ------------------------------------------------------------


@pytest.mark.parametrize(("left", "end"), [(3 * HOUR, 60 + 3 * HOUR), (None, 60 + DAY)])
def test_an_auction_without_a_post_was_posted_a_day_before_its_end(
    left: int | None, end: int
) -> None:
    play = Play()
    play.open(0)
    play.own(60, 9, 12, 514, left)
    found = only(play)
    assert (found.end, found.posted, found.looked) == (T0 + end, T0 + end - DAY, T0 + 60)


def test_no_auction_runs_longer_than_a_day() -> None:
    play = Play()
    play.open(0)
    play.own(60, 9, 12, 514, 10**11)  # a file made by hand: in 3,000 years
    found = only(play)
    assert (found.posted, found.end) == (T0 + 60, T0 + 60 + DAY)


def test_the_units_are_those_of_the_row_and_of_the_sold_rows_beside_it() -> None:
    play = Play()
    play.open(0)
    play.own(57, 9, 40, 20_560, 900, sold=1)  # another look
    play.own(60, 9, 3, 1_542, 900, sold=1)
    play.own(60, 9, 12, 514, 3 * HOUR)
    play.own(62, 9, 2, 1_028, 1_200, sold=1)
    play.own(63, 9, 50, 25_700, 1_200, sold=1)  # and one more
    play.own(60, 8, 70, 35_980, 1_200, sold=1)  # another auction
    found = only(play)
    assert (found.units, found.left, found.unit) == (17, 17, 514)


def test_sold_rows_alone_are_no_auction() -> None:
    play = Play()
    play.open(0)
    play.own(60, 9, 3, 1_542, 900, sold=1)
    assert up(play) == []


def test_only_the_first_row_counts() -> None:
    play = Play()
    play.open(0)
    play.own(60, 9, 12, 514, 3 * HOUR)
    play.own(600, 9, 7, 514, 3 * HOUR - 540)
    found = only(play)
    assert (found.units, found.looked) == (12, T0 + 60)


@pytest.mark.parametrize(
    ("item", "units"),
    [(BAG, 1), (CLOTH, None)],  # of a commodity nobody knows the units
)
def test_an_auction_that_only_its_id_names_is_one_unit_for_a_day(
    item: int, units: int | None
) -> None:
    play = Play()
    play.open(0)
    play.add(5, "post_ok", id=7, **goods(item), unit=2_000)
    found = only(play)
    assert (found.item, found.sku, found.units, found.left) == (item, item, units, units or 0)
    assert (found.unit, found.bid, found.posted, found.end) == (2_000, None, T0 + 5, T0 + 5 + DAY)
    assert (found.deposit, found.recorded, found.looked, found.house) == (None, False, 0, 111)


@pytest.mark.parametrize("named", [goods(CLOTH) | {"unit": 2_000}, {}])
def test_the_list_tells_what_an_id_without_a_post_is(named: dict[str, Any]) -> None:
    play = Play()
    play.open(0)
    play.add(5, "post_ok", id=7, **named)
    play.own(60, 7, 20, 2_000, 8 * HOUR - 55)
    found = only(play)
    assert (found.item, found.units, found.unit, found.name) == (CLOTH, 20, 2_000, "Cloth")
    assert (found.posted, found.end, found.looked) == (T0 + 5, T0 + 5 + 8 * HOUR, T0 + 60)


def test_an_id_that_names_nothing_and_has_no_post_is_no_auction() -> None:
    assert up(visit((5, "post_ok", {"id": 7}))) == []


def test_an_id_without_a_post_has_the_house_of_its_own_visit() -> None:
    play = Play()
    play.open(0, npc=15677, maps=(1434, 1415))
    play.add(5, "post_ok", id=7)
    play.close(6)
    play.open(60, npc=99_999, maps=None)  # an auctioneer nobody knows
    play.own(62, 7, 20, 2_000, DAY - 57)
    assert only(play).house == 117


def test_an_id_after_the_visit_has_the_house_of_the_visit_that_shows_it() -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, dep=900)
    play.close(6)
    play.add(17, "post_ok", id=7)
    play.open(60, npc=15677, maps=(1434, 1415))
    play.own(62, 7, 20, 2_000, DAY - 55)
    found = only(play)
    assert (found.house, found.deposit) == (117, None)


# --- what happens to an auction -----------------------------------------------------------


def test_what_the_player_took_back_and_what_was_sold() -> None:
    """The game says `gone` for both, also when only a part was sold."""
    play = Play()
    play.open(0)
    play.post(5, 20, 100, CLOTH, ids=[7], dep=30)
    play.post(6, 20, 100, CLOTH, ids=[8], dep=30)
    play.add(50, "gone", id=7)
    play.add(60, "cancel", id=7)
    play.add(60, "gone", id=7)
    play.add(90, "gone", id=8)
    play.add(96, "cancel", id=99)  # an auction nobody knows
    play.add(97, "gone", id=99)
    [first, second] = up(play)
    assert (first.cancelled, first.gone) == (T0 + 60, [T0 + 60])
    assert (second.cancelled, second.gone) == (None, [])


def test_the_answer_to_a_cancellation_names_the_house() -> None:
    """One answer for each, in the order of the clicks [A7]."""
    play = Play()
    play.open(0)
    play.post(5, 3, 100, BAG, ids=[7, 8, 9], dep=30)
    play.add(50, "cancel", id=8)
    play.add(51, "cancel", id=7)
    play.add(52, "gone", id=111)
    play.add(53, "gone", id=111)
    play.add(54, "gone", id=111)  # the answer to nothing
    assert [a.gone for a in up(play)] == [[T0 + 53], [T0 + 52], []]


def test_one_that_sold_while_its_cancellation_waited() -> None:
    """The answer that names the house is about the other one."""
    play = Play()
    play.open(0)
    play.post(5, 2, 100, BAG, ids=[7, 8], dep=30)
    play.add(50, "cancel", id=7)
    play.add(51, "cancel", id=8)
    play.add(52, "gone", id=7)
    play.add(53, "gone", id=111)
    assert [a.gone for a in up(play)] == [[T0 + 52], [T0 + 53]]


@pytest.mark.parametrize(("house", "wait", "answers"), [(111, 30, 1), (117, 30, 1), (111, 31, 0)])
def test_an_answer_comes_within_half_a_minute(house: int, wait: int, answers: int) -> None:
    play = Play()
    play.open(0)
    play.post(5, 1, 100, BAG, ids=[7], dep=30)
    play.add(50, "cancel", id=7)
    play.add(50 + wait, "gone", id=house)
    assert len(only(play).gone) == answers


def test_the_answer_to_a_cancellation_comes_in_its_session() -> None:
    before = Play()
    before.open(0)
    before.post(5, 1, 100, BAG, ids=[7], dep=30)
    before.add(50, "cancel", id=7)
    after = Play(60, prev=before)
    after.add(70, "gone", id=111)
    assert only(before, after).gone == []


def test_own_auctions_come_in_the_order_of_time_and_id() -> None:
    play = Play()
    play.open(0)
    play.post(5, 2, 9, BAG, ids=[8, 7])
    play.own(20, 3, 5, 9, HOUR)  # posted 23 hours before
    assert [a.id for a in up(play)] == [3, 7, 8]


# --- a record that lacks a field, and files made by hand ----------------------------------


def gaps() -> Iterator[tuple[str, str]]:
    """Every field that a record of an own auction can lack."""
    for kind in ("open", "post", "post_yes", "post_ok", "refused", "own"):
        for field in KINDS[kind].keys() - set(NEEDED.get(kind, ())):
            yield kind, field


@pytest.mark.parametrize(("kind", "field"), sorted(gaps()))
def test_no_field_has_to_be_there(kind: str, field: str) -> None:
    play = Play()
    play.open(0)
    play.post(5, 20, 2_000, bid=1_900, dep=900)
    play.add(5, "post_ask")
    play.post(6, 20, 2_000, bid=1_900, dep=900, kind="post_yes")
    play.add(6, "refused", code=10)
    play.add(7, "post_ok", id=7, **goods(CLOTH), unit=2_000)
    play.own(20, 7, 20, 2_000, DAY - 13, bid=1_900)
    play.own(20, 8, 20, 2_000, DAY - 13, bid=1_900)
    for record in play.records:
        if record["k"] == kind:
            record.pop(field, None)
    assert [a.id for a in up(play)] == [7, 8]


def quick(play: Play, limit: float = 10) -> list[Auction]:
    """The own auctions of a file as large as it may be, in at most `limit` seconds."""
    world, records = World(), play.records
    for at in range(0, len(records), 5_000):
        play.records = records[at : at + 5_000]
        world.add(play)
    reading = read(world.source(), ALDA)
    start = time.monotonic()
    found = auctions(reading)
    assert time.monotonic() - start < limit
    return found


def test_many_posts_that_get_no_id() -> None:
    play = Play()
    play.open(0)
    for n in range(40_000):
        play.post(5 + n // 1_000, 1, 9, BAG)
    play.add(50, "post_ok", id=7, **goods(BAG), unit=9)
    assert len(quick(play)) == 1


def test_many_posts_that_wait_for_their_ids() -> None:
    play = Play()
    play.open(0)
    for n in range(20_000):
        play.post(5 + n // 1_000, 500, 9, BAG, dep=n)
    for n in range(20_000):
        play.add(30 + n // 1_000, "post_ok", id=n, **goods(BAG), unit=9)
    found = quick(play)
    assert len(found) == 20_000
    assert found[0].deposit == 20_000 - 200  # the older ones have given up


def test_many_ids_that_the_list_puts_right() -> None:
    play = Play()
    play.open(0)
    for _ in range(10_000):
        play.post(5, 1, 9, LEATHER, dep=1)
    for n in range(10_000):
        play.post(5, 1, 9, CLOTH, ids=[n], dep=2, named=False)
    for n in range(10_000):
        play.own(20, n, 1, 9, DAY, LEATHER)
    found = quick(play)
    assert {a.deposit for a in found} == {1}


def test_many_rows_of_one_auction() -> None:
    play = Play()
    play.open(0)
    play.add(4, "cancel", id=7)
    for _ in range(30_000):
        play.own(5, 7, 1, 9, 900, sold=1)
        play.own(5, 7, 1, 9, 900)
        play.add(5, "gone", id=7)
    [found] = quick(play)
    assert (found.units, len(found.gone)) == (30_001, 30_000)
