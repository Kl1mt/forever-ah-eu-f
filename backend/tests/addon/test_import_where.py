"""P18: where an auction took place, and which goods it was about (spec 13 section 2)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from fah.addon.model import ALLIANCE, BLACKWATER, HORDE, Visits, read_link
from fah.addon.where import HOUSE_NAMES, house_of_letter, house_of_visit, visits_of
from tests.addon.records import ALDA, CATALOGUE, CLOTH, T0, TUNIC, Play, World, link
from tests.conftest import FIXTURES


@pytest.mark.parametrize(
    ("maps", "npc", "home", "house"),
    [
        ([1453, 1415], 8670, ALLIANCE, ALLIANCE),
        ([1434, 1415], 15677, ALLIANCE, BLACKWATER),
        ([1434, 1415], 99999, HORDE, BLACKWATER),
        ([1454, 1414], 99999, HORDE, HORDE),
        ([1455, 1415], 99999, ALLIANCE, ALLIANCE),
        (None, 99999, ALLIANCE, None),
        # the other neutral places, and the auctioneers by themselves
        ([1446, 1414], 99999, ALLIANCE, BLACKWATER),
        ([1452, 1414], None, ALLIANCE, BLACKWATER),
        (None, 9858, HORDE, BLACKWATER),
        (None, 15681, HORDE, BLACKWATER),
        (None, 8661, HORDE, BLACKWATER),
        (None, 8669, ALLIANCE, ALLIANCE),
        (None, 8670, HORDE, HORDE),
        ([], None, ALLIANCE, None),
    ],
)
def test_the_house_of_a_visit(
    maps: list[int] | None, npc: int | None, home: int, house: int | None
) -> None:
    assert house_of_visit(maps, npc, home) == house


def test_a_letter_comes_from_the_house_that_signs_it_in_every_language() -> None:
    index = json.loads((FIXTURES / "house_index.json").read_bytes())
    houses = [a for a in index["auctions"] if a["id"] in (111, 114, 117)]
    names = {name: a["id"] for a in houses for name in a["name"].values()}
    assert names == HOUSE_NAMES
    assert len(names) == 33
    for name, house in names.items():
        assert house_of_letter({"from": name}, ALLIANCE) == house


@pytest.mark.parametrize(
    ("total", "cut", "house"),
    [
        (100_000, 5_000, HORDE),
        (100_000, 5_001, BLACKWATER),
        (100_000, 15_000, BLACKWATER),
        (12, 1, BLACKWATER),  # 5% of 12, rounded down, is 0
        (20, 1, HORDE),
        (6, 0, None),
        (6, None, None),
        (None, 1, None),
    ],
)
def test_the_cut_of_a_sale_tells_the_house(
    total: int | None, cut: int | None, house: int | None
) -> None:
    letter = {"type": "seller", "bid": total, "cut": cut}
    given = {name: value for name, value in letter.items() if value is not None}
    assert house_of_letter(given, HORDE) == house


def test_the_sender_counts_before_the_cut_and_an_unknown_one_decides_nothing() -> None:
    sale = {"type": "seller", "bid": 100_000, "cut": 15_000}
    assert house_of_letter(sale | {"from": "Alliance Auction House"}, ALLIANCE) == ALLIANCE
    assert house_of_letter(sale | {"from": "Fremder Spieler"}, ALLIANCE) == BLACKWATER
    assert house_of_letter({"from": "Fremder Spieler"}, ALLIANCE) is None
    assert house_of_letter({"type": "buyer", "bid": 100, "cut": 5}, ALLIANCE) is None


@pytest.mark.parametrize(
    ("text", "item", "key"),
    [
        ("item:9809::::::::29:1485::1:1:12728:1:28:4512:::::", 9809, "12728"),
        ("item:2589::::::::29:1485:::::::", 2589, ""),
        ("item:9809::::::::29:1485::1:2:12735:3524::::", 9809, "12735"),  # a preview
        ("item:9809::::::::29:1485::1:2:12735:12001::::", 9809, "12001.12735"),
    ],
)
def test_item_and_bonus_key_of_a_link(text: str, item: int, key: str) -> None:
    assert read_link(text) == (item, key)


def test_goods_are_known_by_their_link_and_a_commodity_by_its_item() -> None:
    assert CATALOGUE.sku_of(TUNIC, link(TUNIC, "12728")) == 101
    assert CATALOGUE.sku_of(TUNIC, link(TUNIC, "12735:3524")) == 102
    assert CATALOGUE.sku_of(None, link(TUNIC, "12735")) == 102
    assert CATALOGUE.sku_of(CLOTH, link(CLOTH, "12728")) == CLOTH
    assert CATALOGUE.sku_of(CLOTH, None) == CLOTH
    # never seen: no sku is made up for it
    assert CATALOGUE.sku_of(TUNIC, link(TUNIC, "12729")) is None
    assert CATALOGUE.sku_of(TUNIC, None) is None
    assert CATALOGUE.sku_of(TUNIC, "no link") is None
    assert CATALOGUE.sku_of(None, None) is None


def visits(*plays: Play) -> Visits:
    return visits_of(World(*plays).source().records[ALDA], ALLIANCE)


def spans(found: Visits) -> list[tuple[int, int, int | None]]:
    return [(v.start - T0, v.end - T0, v.house) for v in found.visits]


def test_a_visit_holds_every_record_from_its_open_to_its_close() -> None:
    play = Play()
    before = play.taken(3, "AAAA0001-1-1")
    first = play.open(5)
    during = play.buy(10, 5, 500)
    last = play.close(60)
    after = play.buy(70, 5, 500)
    found = visits(play)
    assert spans(found) == [(5, 60, ALLIANCE)]
    [visit] = found.visits
    assert visit.id == first
    assert all(found.during[r] is visit for r in (first, during, last))
    assert before not in found.during
    assert after not in found.during
    assert found.house(during) == ALLIANCE
    assert found.house(after) is None


@pytest.mark.parametrize(
    ("second", "house"),
    [
        ({"npc": 15677, "maps": None}, BLACKWATER),
        ({"npc": None, "maps": (1434, 1415)}, BLACKWATER),
        ({"npc": None, "maps": (1455, 1415)}, ALLIANCE),
        ({"npc": None, "maps": None}, None),
    ],
)
def test_what_a_second_open_tells_belongs_to_the_same_visit(
    second: dict[str, Any], house: int | None
) -> None:
    play = Play()
    play.open(5, npc=99999, maps=None)
    play.open(7, **second)
    play.close(60)
    assert spans(visits(play)) == [(5, 60, house)]


def test_a_second_open_comes_at_most_two_seconds_later() -> None:
    play = Play()
    play.open(5, npc=99999, maps=None)
    play.open(8, npc=15677, maps=None)
    play.close(60)
    assert spans(visits(play)) == [(5, 8, None), (8, 60, BLACKWATER)]


@pytest.mark.parametrize(
    "first", [{"npc": 15677, "maps": None}, {"npc": None, "maps": (1434, 1415)}]
)
def test_a_second_open_that_tells_nothing_takes_nothing_away(first: dict[str, Any]) -> None:
    play = Play()
    play.open(5, **first)
    play.add(6, "open")
    assert spans(visits(play)) == [(5, 6, BLACKWATER)]


def test_a_later_open_begins_another_visit() -> None:
    """The close of the first one was not seen."""
    play = Play()
    play.open(5)
    play.buy(10, 5, 500)
    second = play.open(15, npc=15677, maps=(1434, 1415))
    play.close(20)
    found = visits(play)
    assert spans(found) == [(5, 15, ALLIANCE), (15, 20, BLACKWATER)]
    assert found.house(second) == BLACKWATER


def test_a_visit_ends_with_its_session() -> None:
    first, crashed = Play(), Play(1000)
    first.open(5)
    first.add(60, "end")
    first.buy(70, 5, 500)
    crashed.open(1005)
    crashed.buy(1010, 5, 500)
    after = Play(2000)
    after.buy(2010, 5, 500)
    assert spans(visits(first, crashed, after)) == [(5, 60, ALLIANCE), (1005, 1012, ALLIANCE)]


def test_a_visit_ends_where_another_file_goes_on() -> None:
    one, two = Play(), Play(1000, db="BBBB0002")
    one.open(5)
    one.buy(10, 5, 500)
    elsewhere = two.buy(1010, 5, 500)
    found = visits(one, two)
    assert spans(found) == [(5, 12, ALLIANCE)]
    assert elsewhere not in found.during
