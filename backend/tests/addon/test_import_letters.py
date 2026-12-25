"""P18: the letters of a character, each of them once (spec 13 section 4, "For the last four rows"),
and what is read from one (3.2, 3.5)."""

from __future__ import annotations

import time
import tracemalloc
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

import pytest

from fah.addon.chunks import KINDS, NEEDED
from fah.addon.letters import about, copies, name_inside, read, units_of
from fah.addon.model import DAY, Letter, Session
from tests.addon.records import (
    AGILITY,
    ALDA,
    BAG,
    BERT,
    CLOTH,
    HEALING,
    LEATHER,
    T0,
    TUNIC,
    Play,
    World,
    link,
)

ONE, TWO = "AAAA0001", "BBBB0002"  # two computers
LATER = 40_000


def letters(*plays: Play) -> Sequence[Letter]:
    return read(World(*plays).source(), ALDA).letters


def came(*plays: Play) -> list[int]:
    """When the letters arrived, in seconds after `T0`."""
    return [m.at - T0 for m in letters(*plays)]


def sales(play: Play, seen: int, *at: int) -> list[str]:
    """Equal sale letters that came at these times."""
    return [play.sold(seen, t, 4, 8_000) for t in at]


# --- the last rows of the table in section 4 ----------------------------------------------------


def test_two_computers_saw_the_same_two_equal_sale_letters() -> None:
    one, two = Play(), Play(LATER, db=TWO)
    first = sales(one, 9_000, 5_000, 5_003)
    second = sales(two, 41_000, 5_000, 5_003)
    found = letters(one, two)
    assert [m.ids for m in found] == [[a, b] for a, b in zip(first, second, strict=True)]
    assert [m.first.id for m in found] == first
    assert [m.seen - T0 for m in found] == [9_000, 9_000]


def test_the_second_computer_saw_three_of_them() -> None:
    one, two = Play(), Play(LATER, db=TWO)
    sales(one, 9_000, 5_000, 5_003)
    *_, third = sales(two, 41_000, 5_000, 5_003, 5_006)
    found = letters(one, two)
    assert [len(m.ids) for m in found] == [2, 2, 1]
    assert found[2].ids == [third]


def test_two_equal_sales_forty_seconds_apart_each_seen_on_one_computer() -> None:
    one, two = Play(), Play(LATER, db=TWO)
    sales(one, 9_000, 5_000)
    sales(two, 41_000, 5_040)
    assert came(one, two) == [5_000, 5_040]


def test_an_older_file_was_put_back_and_records_three_letters_again() -> None:
    before = Play()
    lost = Play(LATER, prev=before)
    sales(lost, 41_000, 5_000, 5_003, 5_006)
    again = Play(80_000, prev=before)  # this file does not know the session at 40,000
    sales(again, 81_000, 5_000, 5_003, 5_006)
    assert came(before, lost, again) == [5_000, 5_003, 5_006]


@pytest.mark.parametrize(
    ("taken", "seen_again", "count"),
    [
        (9_010, 41_000, 2),  # it lay in the player's bags when the second computer saw one
        (41_000, 41_000, 1),  # in the same second nobody knows
        (42_000, 41_000, 1),
        (None, 41_000, 1),
    ],
)
def test_a_letter_that_was_taken_before_cannot_be_seen_again(
    taken: int | None, seen_again: int, count: int
) -> None:
    one, two = Play(), Play(LATER, db=TWO)
    [record] = sales(one, 9_000, 5_000)
    if taken is not None:
        one.taken(taken, record)
    sales(two, seen_again, 5_004)
    assert len(letters(one, two)) == count


@pytest.mark.parametrize(("taken", "count"), [(8_999, 2), (9_000, 1)])
def test_a_letter_that_was_taken_before_the_first_look_of_the_other_session(
    taken: int, count: int
) -> None:
    """The other way round: the session that began later has seen and taken its letter while the
    earlier one was still running."""
    one, two = Play(), Play(1_000, db=TWO)
    sales(one, 9_000, 5_000)
    [record] = sales(two, 6_000, 5_004)
    two.taken(taken, record)
    assert len(letters(one, two)) == count


def test_a_letter_that_was_taken_before_it_had_loaded_cannot_be_seen_again() -> None:
    """No record `taken` follows it: that it was taken is why it is there (spec 12 section 6)."""
    one, two = Play(), Play(LATER, db=TWO)
    one.sold(9_000, 5_000, 4, 8_000, part=1)
    sales(two, 41_000, 5_004)
    assert came(one, two) == [5_000, 5_004]
    # The other way round it is the letter that the first computer has seen in the box.
    one, two = Play(), Play(LATER, db=TWO)
    sales(one, 9_000, 5_000)
    two.sold(41_000, 5_004, 4, 8_000, part=1)
    assert came(one, two) == [5_000]


# --- when sessions know each other ----------------------------------------------------------------


def test_an_unfinished_letter_can_be_one_that_the_file_knows() -> None:
    """After a /reload the client can load the texts of a letter once more. Taken before that, the
    addon cannot know it again and records it a second time (spec 12 section 6)."""
    first = Play()
    sales(first, 9_000, 5_000)
    after = Play(9_100, prev=first)
    after.sold(9_110, 5_004, 4, 8_000, part=1)
    assert came(first, after) == [5_000]
    # the same letter only once, and only one of ten seconds
    after.sold(9_111, 5_005, 4, 8_000, part=1)
    after.sold(9_112, 5_050, 4, 8_000, part=1)
    assert came(first, after) == [5_000, 5_005, 5_050]


@pytest.mark.parametrize("taken", [9_050, 9_105, 9_300])
def test_an_unfinished_letter_is_none_that_was_taken_under_its_own_name(taken: int) -> None:
    first = Play()
    [record] = sales(first, 9_000, 5_000)
    after = Play(9_100, prev=first)
    after.sold(9_110, 5_004, 4, 8_000, part=1)
    after.taken(taken, record)
    assert came(first, after) == [5_000, 5_004]


def test_an_unfinished_look_does_not_hide_who_knows_the_letter() -> None:
    """The file was put back after the second session, whose times overlap with the third."""
    first = Play()
    [record] = sales(first, 9_000, 5_000)
    second = Play(9_100, prev=first)
    unfinished = second.sold(9_300, 5_000, 4, 8_000, part=1)
    third = Play(9_150, prev=first)
    again = third.sold(9_200, 5_000, 4, 8_000)
    assert [m.ids for m in letters(first, second, third)] == [[record, unfinished], [again]]


def test_two_equal_letters_of_one_session_are_two() -> None:
    play = Play()
    sales(play, 9_000, 5_000, 5_000)
    play.sold(9_002, 5_000, 4, 8_000, part=1)  # gone before it had loaded
    assert came(play) == [5_000, 5_000, 5_000]


def test_what_a_file_records_again_is_another_letter() -> None:
    """The addon knows the letters of its own file, also over sessions of other characters."""
    first = Play()
    sales(first, 9_000, 5_000)
    other = Play(20_000, guid=BERT, prev=first)
    empty = Play(30_000, prev=other)
    last = Play(LATER, prev=empty)
    sales(last, 41_000, 5_004)
    assert len(letters(first, other, empty, last)) == 2


def test_a_missing_header_on_the_way_counts_as_known() -> None:
    first = Play()
    sales(first, 9_000, 5_000)
    lost = Play(20_000, prev=first)
    last = Play(LATER, prev=lost)
    sales(last, 41_000, 5_004)
    assert len(letters(first, lost, last)) == 2
    assert len(letters(first, last)) == 2  # its part of the file was damaged
    after = Play(50_000, prev=last)
    sales(after, 51_000, 5_008)
    assert len(letters(first, last, after)) == 3
    # so does the header of the session that shows the letter
    source = World(first, last).source()
    headers = {key: s for key, s in source.sessions.items() if s.number != last.number}
    assert len(read(replace(source, sessions=headers), ALDA).letters) == 2


def test_a_session_after_the_missing_one_is_not_known_by_it() -> None:
    """An older file was put back, whose last session is missing here: it knows what came before
    that session, and not what the other file has seen since."""
    first = Play()
    sales(first, 9_000, 5_000)
    lost = Play(20_000, prev=first)
    elsewhere = Play(30_000, prev=first)
    sales(elsewhere, 31_000, 7_000)
    last = Play(LATER, prev=lost)
    sales(last, 41_000, 5_004, 7_004)
    assert came(first, elsewhere, last) == [5_000, 5_004, 7_000]
    # Nor does it matter that a file older than all of them has shown the first letter since.
    oldest = Play(35_000)
    sales(oldest, 36_000, 5_002)
    assert came(first, oldest, last) == [5_000, 5_004, 7_004]


def test_a_session_beside_the_chain_is_not_known() -> None:
    """Not even when it lies before one that is."""
    elsewhere = Play()  # another copy of the file, that was put back afterwards
    sales(elsewhere, 9_000, 5_000)
    before = Play(20_000)
    last = Play(LATER, prev=before)
    sales(last, 41_000, 5_004)
    assert came(elsewhere, before, last) == [5_000]


def test_a_file_copied_to_a_second_computer() -> None:
    """Both go on with the same file id and take turns, and each knows only its own sessions."""
    before = Play()
    one = Play(10_000, prev=before)
    two = Play(20_000, prev=before)
    for play, seen in ((one, 11_000), (two, 21_000)):
        sales(play, seen, 5_000)
    assert [len(m.ids) for m in letters(before, one, two)] == [2]
    # what the first one records now is new to it, whatever the second one did in between
    one_again = Play(30_000, prev=one)
    sales(one_again, 31_000, 5_004)
    assert [len(m.ids) for m in letters(before, one, two, one_again)] == [2, 1]
    two_again = Play(LATER, prev=two)
    sales(two_again, 41_000, 5_004)
    assert [len(m.ids) for m in letters(before, one, two, one_again, two_again)] == [2, 2]


@pytest.mark.parametrize(
    ("before", "count"),
    [
        ((T0 + 1_000, T0), 2),  # each names the other one, and only the earlier one can be known
        ((T0, T0 + 1_000), 1),  # each names itself, so nobody knows the other one
    ],
)
def test_headers_that_go_round_in_a_circle_end_somewhere(
    before: tuple[int, int], count: int
) -> None:
    """The reader of the file drops such a `prev`; the letters do not depend on that."""
    one, two = Play(), Play(1_000)
    sales(one, 9_000, 5_000)
    sales(two, 9_000, 5_000)
    source = World(one, two).source()
    headers = {
        (s.db, s.number): Session(s.db, s.number, ALDA, prev, 0, "enUS", "1.0")
        for s, prev in zip(source.sessions.values(), before, strict=True)
    }
    assert len(read(replace(source, sessions=headers), ALDA).letters) == count


# --- which letters are equal --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "same"),
    [
        ({}, True),
        ({"count": 5}, False),
        ({"bid": 8_001}, False),
        ({"cut": 401}, False),
        ({"dep": 8}, False),
        ({"buyout": 1}, False),
        ({"type": "seller_temp_invoice"}, False),
        ({"what": "won"}, False),
        ({"name": "Leather"}, False),
        ({"gold": 1, "from": "Fremder Spieler"}, True),  # these prove nothing
        ({"goods": [(BAG, 1)]}, True),  # an invoice says it all
    ],
)
def test_what_the_text_of_two_equal_letters_has_in_common(
    changes: dict[str, Any], same: bool
) -> None:
    text: dict[str, Any] = {"count": 4, "bid": 8_000, "cut": 400, "dep": 9}
    text |= {"type": "seller", "what": "sold", "name": "Cloth"}
    one, two = Play(), Play(LATER, db=TWO)
    one.letter(9_000, 5_000, **text)
    two.letter(41_000, 5_000, **text | changes)
    assert len(letters(one, two)) == (1 if same else 2)


@pytest.mark.parametrize(
    ("goods", "bonus", "same"),
    [
        ([(TUNIC, 1), (TUNIC, 2)], AGILITY, True),
        ([(TUNIC, 2), (TUNIC, 1)], AGILITY, True),  # in another order
        ([(TUNIC, 1), (TUNIC, 1)], AGILITY, False),
        ([(TUNIC, 3)], AGILITY, False),
        ([(TUNIC, 1), (TUNIC, 2)], HEALING, False),
        ([(BAG, 1), (BAG, 2)], AGILITY, False),
        ([], "", False),
    ],
)
def test_without_an_invoice_the_goods_tell_letters_apart(
    goods: list[tuple[int, int]], bonus: str, same: bool
) -> None:
    text: dict[str, Any] = {"what": "expired", "name": "Tunic", "inside": "Tunic"}
    one, two = Play(), Play(LATER, db=TWO)
    one.letter(9_000, 5_000, goods=[(TUNIC, 1), (TUNIC, 2)], bonus=AGILITY, **text)
    two.letter(41_000, 5_000, goods=goods, bonus=bonus, **text)
    assert len(letters(one, two)) == (1 if same else 2)


def test_goods_without_a_link_are_told_apart_by_their_item() -> None:
    one, two = Play(), Play(LATER, db=TWO)
    for play, seen, item in ((one, 9_000, CLOTH), (two, 9_000, LEATHER), (two, 9_000, CLOTH)):
        slots = [[item, None, 5, None]]
        play.add(seen, "letter", what="expired", seen=T0 + seen, left=29.5, att=slots)
    assert [m.item for m in letters(one, two)] == [CLOTH, LEATHER]


def test_the_level_of_the_character_in_a_link_does_not_matter() -> None:
    one, two = Play(), Play(LATER, db=TWO)
    one.back(9_000, 5_000, 1, BAG)
    two.back(41_000, 5_000, 1, BAG)
    two.records[-1]["att"][0][1] = link(BAG).replace(":29:", ":30:")
    assert len(letters(one, two)) == 1


@pytest.mark.parametrize(
    ("languages", "same"),
    [
        (("enUS", "deDE"), True),
        (("enUS", "enUS"), False),
        ((None, "deDE"), False),  # nobody knows whether they differ
        (("enUS", None), False),
        ((None, None), False),
    ],
)
def test_names_are_compared_only_in_one_language(
    languages: tuple[str | None, str | None], same: bool
) -> None:
    one, two = Play(), Play(LATER, db=TWO)
    for play, language in ((one, languages[0]), (two, languages[1])):
        play.header["locale"] = language
    one.sold(9_000, 5_000, 4, 8_000, name="Cloth")
    two.sold(41_000, 5_000, 4, 8_000, name="Stoff")
    assert len(letters(one, two)) == (1 if same else 2)


def test_a_name_is_compared_with_that_of_the_same_language() -> None:
    names = {"deDE": "Stoff", "enUS": "Cloth"}
    plays = [Play(i * LATER, db=f"CCCC000{i}") for i in range(3)]
    for i, (play, language) in enumerate(zip(plays, ("deDE", "enUS", "deDE"), strict=True)):
        play.header["locale"] = language
        play.sold(i * LATER + 9_000, 5_000, 4, 8_000, name=names[language])
    assert [len(m.ids) for m in letters(*plays)] == [3]


@pytest.mark.parametrize(("apart", "same"), [(10, True), (11, False), (-10, True), (-11, False)])
def test_the_ends_of_their_life_are_at_most_ten_seconds_apart(apart: int, same: bool) -> None:
    one, two = Play(), Play(LATER, db=TWO)
    # whole days left, so that no rounding of the decimals decides
    one.add(9_000, "letter", type="seller", seen=T0 + 9_000, left=29)
    two.add(41_000, "letter", type="seller", seen=T0 + 9_000 + apart, left=29)
    assert len(letters(one, two)) == (1 if same else 2)


def test_the_closest_ends_belong_together() -> None:
    """Taken in the order of time, 5,009 would go with 5,000, and 5,018 with 5,009: one sale
    would be lost."""
    one, two = Play(), Play(LATER, db=TWO)
    first, second = sales(one, 9_000, 5_000, 5_009)
    third, fourth = sales(two, 41_000, 5_009, 5_018)
    assert [m.ids for m in letters(one, two)] == [[first], [second, third], [fourth]]


def test_the_letter_is_the_look_of_the_session_that_began_first() -> None:
    """Whatever its file is called. Another one can have looked into the mailbox before."""
    two, one = Play(db=TWO), Play(1_000)
    [first], [second] = sales(two, 9_000, 5_000), sales(one, 6_000, 5_002)
    [m] = letters(one, two)
    assert (m.first.id, m.ids, m.at - T0, m.seen - T0) == (first, [first, second], 5_000, 6_000)


def test_of_two_sessions_that_began_in_one_second_the_file_decides() -> None:
    """And not which of them has written more before the letter."""
    one, two = Play(), Play(db=TWO)
    one.open(10)
    [first], [second] = sales(one, 9_000, 5_000), sales(two, 9_000, 5_000)
    assert [m.ids for m in letters(one, two)] == [[first, second]]


def test_a_third_computer_can_have_seen_what_two_have() -> None:
    plays = [Play(i * LATER, db=f"CCCC000{i}") for i in range(3)]
    for i, play in enumerate(plays):
        sales(play, i * LATER + 9_000, 5_000 + i)
    assert [len(m.ids) for m in letters(*plays)] == [3]


# --- many of them ------------------------------------------------------------------------------


@pytest.mark.parametrize(("bags", "gone"), [(100, 60), (300, 0), (300, 150)])
def test_bags_that_nobody_wanted_come_back_within_a_few_seconds(bags: int, gone: int) -> None:
    """The first computer saw all of them and took some; the second one sees the others."""
    one, two = Play(), Play(LATER, db=TWO)
    records = [one.back(9_000, 5_000 + i // 50, 1, BAG) for i in range(bags)]
    for record in records[:gone]:
        one.taken(9_010, record)
    for i in range(gone, bags):
        two.back(41_000, 5_000 + i // 50, 1, BAG)
    seen_by = [len(m.ids) for m in letters(one, two)]
    assert seen_by == [1] * gone + [2] * (bags - gone)


def test_many_looks_at_a_mailbox_that_shows_the_newest_first() -> None:
    """Twelve letters in each of forty seconds. The first computer took every other one before the
    second one saw the rest."""
    one, two = Play(), Play(LATER, db=TWO)
    for second in reversed(range(40)):
        for record in sales(one, 9_000, *[5_000 + second] * 12)[::2]:
            one.taken(9_500, record)
        sales(two, 41_000, *[5_000 + second] * 6)
    found = letters(one, two)
    assert [len(m.ids) for m in found].count(2) == 240
    assert len(found) == 480


def test_one_more_of_many_is_not_the_next_one_that_came_later() -> None:
    one, two = Play(), Play(LATER, db=TWO)
    sales(one, 9_000, *[5_000] * 250, 5_050)
    sales(two, 41_000, *[5_000] * 251)
    seen_by = [len(m.ids) for m in letters(one, two)]
    assert seen_by == [2] * 250 + [1, 1]


def test_equal_letters_in_a_file_made_by_hand_cost_little() -> None:
    chain: list[Play] = []
    for i in range(2_000):  # one after the other in one file: none is a copy
        chain.append(Play(i, prev=chain[-1] if chain else None))
    apart = [Play(i, db=TWO) for i in range(2_000)]  # none of these knows another one
    for play in chain + apart:
        for _ in range(3):
            play.sold(9_000, 5_000, 1, 100)
    source = World(*chain, *apart).source()
    began = time.perf_counter()
    found = read(source, ALDA).letters
    assert time.perf_counter() - began < 5
    assert len(found) == 6_000
    assert sorted(len(m.ids) for m in found)[-3:] == [2_001] * 3


def test_thousands_of_equal_letters_need_little_memory() -> None:
    """Each of the 200 can be any of the 5,000: a million pairs."""
    one, two = Play(), Play(LATER, db=TWO)
    sales(one, 9_000, *[5_000] * 200)
    sales(two, 41_000, *[5_000] * 5_000)
    source = World(one, two).source()
    tracemalloc.start()
    found = read(source, ALDA).letters
    _, most = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert sorted(len(m.ids) for m in found) == [1] * 4_800 + [2] * 200
    assert most < 30_000_000


def test_no_chain_of_sessions_is_followed_twice() -> None:
    """Also when the sessions on it show no letters: a year of logins, then a thousand that each
    know all of them."""
    chain: list[Play] = []
    for i in range(1_000):
        chain.append(Play(i, prev=chain[-1] if chain else None))
    show = [Play(1_000 + i, prev=chain[-1]) for i in range(1_000)]
    for play in show:
        sales(play, 9_000, 5_000)
    source = World(*chain, *show).source()
    asked = []

    class Sessions(dict[tuple[str, int], Session]):
        def get(self, key: tuple[str, int], default: Any = None) -> Any:
            asked.append(key)
            return super().get(key, default)

    found = read(replace(source, sessions=Sessions(source.sessions)), ALDA).letters
    assert [len(m.ids) for m in found] == [1_000]
    assert len(asked) < 10_000


# --- what is read from a letter ------------------------------------------------------------------


def test_time_goods_and_units_of_a_letter() -> None:
    play = Play()
    goods = [(TUNIC, 10), (TUNIC, 10), (TUNIC, 4)]  # one stack in three places [A12]
    record = play.letter(9_000, 5_000, what="expired", goods=goods, bonus=AGILITY)
    [m] = letters(play)
    assert (m.at - T0, m.seen - T0, m.item, m.sku, m.inside) == (5_000, 9_000, TUNIC, 101, 24)
    assert (m.first.id, m.ids, m.data["what"]) == (record, [record], "expired")


@pytest.mark.parametrize(
    ("seen", "left", "at"),
    [
        (T0, 30, T0),
        (T0 + 1, 29.99999, T0),  # 0.136 seconds after `T0`
        (T0, 29.999994, T0 - 1),  # 0.5184 seconds before
        (T0, 29.999995, T0),  # 0.432 before
        (T0, 0, T0 - 30 * DAY),
    ],
)
def test_a_letter_came_thirty_days_before_its_end(seen: int, left: float, at: int) -> None:
    play = Play()
    play.add(0, "letter", seen=seen, left=left)
    [m] = letters(play)
    assert m.at == at


def test_letters_come_in_the_order_of_their_arrival() -> None:
    first, second = Play(), Play(LATER, prev=None, db=TWO)
    late = first.sold(9_000, 8_000, 1, 100)
    two_of_one_second = [first.sold(9_000, 7_000, n, 100) for n in (1, 2)]
    early = second.sold(41_000, 6_000, 3, 100)
    ids = [m.first.id for m in letters(first, second)]
    assert ids == [early, *two_of_one_second, late]


@pytest.mark.parametrize(
    ("slots", "item", "sku", "inside"),
    [
        ([[CLOTH, link(CLOTH), 5, "Cloth"]], CLOTH, CLOTH, 5),
        ([[None, link(CLOTH), 5, None]], CLOTH, CLOTH, 5),  # the link names the item as well
        ([[CLOTH, None, 5, None]], CLOTH, CLOTH, 5),
        ([[CLOTH, link(CLOTH), None, None]], CLOTH, CLOTH, 0),
        ([[None, None, 5, "Cloth"], [LEATHER, None, 3, None]], LEATHER, LEATHER, 3),
        ([[None, None, 5, None]], None, None, 0),
        ([[TUNIC, link(TUNIC, "1"), 5, None]], TUNIC, None, 5),  # the tool has never seen it
        ([[None, "no link", 5, None]], None, None, 5),
        ([[TUNIC, "no link", 5, None]], TUNIC, None, 5),
        ([], None, None, 0),
        (None, None, None, 0),
    ],
)
def test_goods_of_which_something_is_missing(
    slots: list[list[Any]] | None, item: int | None, sku: int | None, inside: int
) -> None:
    play = Play()
    play.add(9_000, "letter", seen=T0 + 9_000, left=29.5, att=slots)
    [m] = letters(play)
    assert (m.item, m.sku, m.inside) == (item, sku, inside)


@pytest.mark.parametrize(
    ("count", "inside", "units"), [(7, 5, 7), (0, 5, 5), (None, 5, 5), (0, 0, 0), (None, 0, 0)]
)
def test_units_of_a_letter(count: int | None, inside: int, units: int) -> None:
    play = Play()
    goods = [(CLOTH, inside)] if inside else []
    play.letter(9_000, 5_000, what="won", type="buyer", goods=goods, count=count)
    [m] = letters(play)
    assert units_of(m) == units


@pytest.mark.parametrize(
    ("fields", "what"),
    [
        ({"type": "buyer", "what": "won"}, "won"),
        ({"type": "buyer", "what": "sold"}, "won"),  # two subjects are equal in one language
        ({"type": "seller", "what": "sold"}, "sold"),
        ({"type": "seller_temp_invoice"}, "unpaid"),
        ({"type": "something new", "what": "sold"}, None),
        ({"what": "won"}, "won"),  # taken before the game had loaded its invoice
        ({"what": "outbid"}, "outbid"),
        ({"what": "expired"}, "expired"),
        ({"what": "cancelled"}, "cancelled"),
        ({}, None),
    ],
)
def test_what_a_letter_is_about(fields: dict[str, str], what: str | None) -> None:
    play = Play()
    play.add(9_000, "letter", seen=T0 + 9_000, left=29.5, name="Cloth", **fields)
    [m] = letters(play)
    assert about(m) == what


@pytest.mark.parametrize(
    ("text", "inside", "called", "what"),
    [
        ("Cloth", ["Cloth"], "Cloth", "won"),
        ("Leather", ["Cloth"], "Cloth", "returned"),
        ("cloth", ["Cloth"], "Cloth", "returned"),  # compared as texts, not looked up
        ("", ["Cloth"], "Cloth", "won"),  # an empty name proves nothing
        (None, ["Cloth"], "Cloth", "won"),
        ("Leather", [""], None, "won"),
        ("Leather", [None], None, "won"),
        ("Leather", [None, "Cloth"], "Cloth", "returned"),
        ("Leather", [], None, "won"),
    ],
)
def test_the_text_of_another_letter(
    text: str | None, inside: list[str | None], called: str | None, what: str
) -> None:
    play = Play()
    slots = [[CLOTH, link(CLOTH), 5, name] for name in inside]
    play.add(9_000, "letter", type="buyer", seen=T0 + 9_000, left=29.5, name=text, att=slots)
    [m] = letters(play)
    assert (name_inside(m), about(m)) == (called, what)


@pytest.mark.parametrize("field", sorted(KINDS["letter"].keys() - set(NEEDED["letter"])))
def test_no_field_has_to_be_there(field: str) -> None:
    """A letter that lacks it is still a letter of its own, and known again."""
    one, two = Play(), Play(LATER, db=TWO)
    for play, seen in ((one, 9_000), (two, 41_000)):
        play.won(seen, 5_000, 5, 500)
        play.back(seen, 6_000, 5)
        for r in play.records:
            r.pop(field, None)
    first, second = letters(one, two)
    assert [len(m.ids) for m in (first, second)] == [2, 2]
    assert units_of(first) == 5


def test_what_a_second_look_leaves_open() -> None:
    """The first look is the letter, also when the second one shows less."""
    one, two = Play(), Play(LATER, db=TWO)
    one.won(9_000, 5_000, 5, 500)
    two.won(41_000, 5_000, 5, 500, goods=[])
    [m] = letters(one, two)
    assert (m.item, m.inside, len(m.ids)) == (CLOTH, 5, 2)


def test_undecided_looks_at_a_letter_share_the_decision_of_another_one() -> None:
    looks = [Play(n * LATER, db=f"AAAA000{n}") for n in range(3)]
    ids = [play.won((n + 1) * LATER, 5_000, 5, 500) for n, play in enumerate(looks)]
    world = World(*looks)
    [m] = read(world.source(), ALDA).letters
    assert m.ids == ids and copies(world.source(), m) == {}
    world.decisions[ids[1]] = "left"
    assert copies(world.source(), m) == {ids[0]: ids[1], ids[2]: ids[1]}


def test_a_character_without_records() -> None:
    world = World(Play(), Play(1, guid=BERT))
    reading = read(world.source(), BERT)
    assert (reading.who.guid, reading.records, reading.letters) == (BERT, (), [])
    assert reading.visits.visits == []
