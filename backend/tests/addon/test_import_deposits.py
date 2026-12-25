"""P18: deposits against the formula (spec 13 section 7, "Report"). The expected numbers are those
of spec 05 section 3 and of the check A6."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from itertools import takewhile
from typing import Any

import psycopg
import pytest

from fah.addon import deposits, store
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
    SWORD,
    Play,
    World,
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
    assert lines[0] == f"deposits, {head}: 1 posts, 1 equal, 0 different"
    assert block(LEFT_OUT, lines) == ["none"]
    play.records[1]["dep"] += 1
    assert told({item: price}, play)[0] == f"deposits, {head}: 1 posts, 0 equal, 1 different"


def test_the_house_of_the_horde() -> None:
    play = Play(0, ORK)
    play.open(0)
    play.post(10, 1, 100, SWORD, [1], dep=6_000)
    assert block("deposits, Horde, 24 h", told({SWORD: 10_000}, play))[0].startswith("1 posts, 1 e")


def test_what_the_game_names_for_goods_that_do_not_stack_is_the_deposit_of_one() -> None:
    """9 pieces at a vendor price of 413 for 8 h: 9 times 82 were paid, and not 743."""
    play = visit()
    play.post(10, 9, 100, BAG, range(1, 10), dur=2, dep=82)
    assert block("deposits, Alliance, 8 h", told({BAG: 413}, play)) == [
        "1 posts, 1 equal, 0 different"
    ]
    play.records[1]["dep"] = 743
    assert block("deposits, Alliance, 8 h", told({BAG: 413}, play)) == [
        "1 posts, 0 equal, 1 different",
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
        "deposits, Alliance, 8 h: 1 posts, 0 equal, 1 different",
        f"  {bolts}: formula 9s, game 9s 1c",
        "deposits, Alliance, 24 h: 4 posts, 1 equal, 3 different",
        f"  {bolts}: formula 27s, game 27s 1c",
        "  1 x Sword (item 91), vendor price 1g: formula 60s, game 7c",
        "deposits, Blackwater, 24 h: 1 posts, 0 equal, 1 different",
        f"  {bolts}: formula 1g 35s, game 27s",
        f"{LEFT_OUT}: none",
    ]


def test_at_most_thirty_differences() -> None:
    play = visit()
    for item in range(1_000, 1_032):
        play.add(10 * (item - 999), "post", item=item, qty=1, dur=3, dep=7)
    lines = block("deposits, Alliance, 24 h", told(dict.fromkeys(range(1_000, 1_032), 100), play))
    assert lines[0] == "32 posts, 0 equal, 32 different"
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
    assert lines[0] == "deposits, Alliance, 24 h: 1 posts, 1 equal, 0 different"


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
        f"Alliance, 2 visits: {faction}; equal to the formula",
        f"Blackwater, 1 visits: {booty_bay}; equal to the formula",
        f"Alliance, 1 visits: 2 h 6s 50c, 8 h 26s, 24 h 78s 1c; formula {faction}",
        f"Blackwater, 1 visits: {faction}; formula {booty_bay}",
        "Alliance, 1 visits: 2 h 6s 50c, 8 h 26s, 24 h ?; not compared",
        "Alliance, 1 visits: 2 h ?, 8 h ?, 24 h ?; not compared",
        f"house not known, 1 visits: {faction}; not compared",
    ]
    assert f"deposit of 1,000 Linen Cloth, Alliance, 2 visits: {faction}; not compared" in told(
        {}, play
    )


def test_an_opening_that_is_written_twice_is_one_visit() -> None:
    """The second one comes half a second later, when the client knows more."""
    play = visit(probe=[None, None, None])
    play.open(1, probe=[650, 2_600, 7_800])
    [line] = [line for line in told({LINEN: 13}, play) if "Linen Cloth" in line]
    assert "Alliance, 1 visits" in line and line.endswith("equal to the formula")


# --- the gold that left the purse ----------------------------------------------------------


def paid(play: Play) -> list[str]:
    return block("deposits and the gold that left the purse", told({}, play))


def left_out(n: int) -> str:
    return (
        f"not compared: {n} posts, where other gold moved or an id, the deposit or the gold is not"
        " known"
    )


@pytest.mark.parametrize("first", ["gold", "post_ok"])
def test_the_deposit_of_every_piece_left_the_purse(first: str) -> None:
    """Whether the game tells of the gold or of the auctions first, nobody knows yet."""
    for left, line in (
        (738, "1 posts, 1 equal, 0 different"),
        (743, "1 posts, 0 equal, 1 different"),
    ):
        play = visit(100_000)
        play.add(9, "post", item=BAG, name="Bag", qty=9, dur=2, dep=82)
        told_gold = [(9, "gold", {"gold": 100_000 - left})]
        told_ids = [(9, "post_ok", {"id": n}) for n in range(9)]
        answers = told_gold + told_ids if first == "gold" else told_ids + told_gold
        for t, kind, data in answers:
            play.add(t, kind, **data)
        play.close(20)
        lines = paid(play)
        assert (lines[0], lines[-1]) == (line, left_out(0))
        if left == 743:
            assert lines[1] == "9 x Bag (item 3): named 7s 38c, paid 7s 43c"


def test_a_commodity_is_one_auction_with_one_deposit() -> None:
    play = visit(5_000)
    play.post(10, 20, 100, BOLT, [1], dep=2_700)
    play.add(11, "gold", gold=2_300)
    play.close(20)
    assert paid(play) == ["1 posts, 1 equal, 0 different", left_out(0)]


def test_posts_that_follow_each_other_fast_are_compared_together() -> None:
    """The gold of the first one is told after the click of the second."""
    play = visit(10_000)
    play.post(1, 1, 100, SWORD, dep=100)
    play.add(1, "post_ok", id=1)
    play.post(1, 2, 100, BAG, dep=30)
    play.add(2, "gold", gold=9_900)
    for number in (2, 3):
        play.add(2, "post_ok", id=number)
    play.add(3, "gold", gold=9_870)
    play.post(4, 5, 100, BOLT, [4], dep=7)
    play.add(5, "gold", gold=9_840)
    play.add(5, "gold", gold=9_833)
    play.close(20)
    assert paid(play) == ["3 posts, 3 equal, 0 different", left_out(0)]
    play.records[-2]["gold"] = 9_832
    assert paid(play) == [
        "3 posts, 0 equal, 3 different",
        "1 x Sword (item 91) and 2 more posts: named 1s 67c, paid 1s 68c",
        left_out(0),
    ]


def test_the_first_post_of_a_line_is_the_one_that_does_not_fit() -> None:
    """A player clicks as soon as the last post is through, and never makes a pause."""
    play = visit(1_000)
    for n, (item, units, dep, left) in enumerate(
        [(SWORD, 1, 100, 900), (BAG, 1, 30, 870), (BOLT, 20, 7, 862), (SWORD, 1, 100, 762)]
    ):
        play.post(10 + n, units, 100, item, [n], dep=dep)
        play.add(10 + n, "gold", gold=left)
    play.close(20)
    assert paid(play) == [
        "4 posts, 2 equal, 2 different",
        "20 x Bolt (item 5) and 1 more posts: named 1s 7c, paid 1s 8c",
        left_out(0),
    ]


@pytest.mark.parametrize(
    ("before", "after", "cost", "line"),
    [
        (2, 1, 100, "1 posts, 1 equal, 0 different"),
        (2, 2, 101, "1 posts, 0 equal, 1 different"),
        (1, 2, 100, "0 posts, 0 equal, 0 different"),
        (1, 2, 101, "0 posts, 0 equal, 0 different"),
        (2, 1, 101, "0 posts, 0 equal, 0 different"),
    ],
)
@pytest.mark.parametrize(
    "other",
    [
        lambda play, t: play.buy(t, 1, 500),
        lambda play, t: play.bid(t, 77, 500, 900),
        lambda play, t: play.add(t, "cancel", id=78),
    ],
)
def test_where_other_gold_moves_nothing_is_said(
    other: Callable[[Play, int], object], before: int, after: int, cost: int, line: str
) -> None:
    """Unless there is a pause between them, or the purse fits before the other click."""
    play = visit(10_000)
    other(play, 10)
    play.add(12, "gold", gold=9_500)
    t = 12 + before
    play.post(t, 1, 100, SWORD, [1], dep=100)
    play.add(t + 1, "gold", gold=9_500 - cost)
    other(play, t + 1 + after)
    play.add(t + 1 + after + 2, "gold", gold=8_900)
    play.close(60)
    assert paid(play)[0] == line


def test_a_post_without_an_answer_to_everything() -> None:
    """An id or the gold is missing, or the deposit was not named."""
    whole = visit(1_000)
    whole.post(10, 2, 100, SWORD, [1, 2], dep=100)
    whole.add(12, "gold", gold=800)
    whole.close(14)
    assert paid(whole) == ["1 posts, 1 equal, 0 different", left_out(0)]
    for gone in ("post_ok", "gold"):
        play = visit(1_000)
        play.records = [r for r in whole.records if r["k"] != gone or r.get("id") == 2]
        assert paid(play) == ["0 posts, 0 equal, 0 different", left_out(1)], gone
    for kind, field in (("post", "dep"), ("post", "qty"), ("open", "gold")):
        play = visit()
        play.records = [
            {k: v for k, v in r.items() if (r["k"], k) != (kind, field)} for r in whole.records
        ]
        assert paid(play) == ["0 posts, 0 equal, 0 different", left_out(1)], field


def test_a_difference_shows_after_a_pause() -> None:
    """Until then some gold can be on its way, and after a crash nobody knows."""
    play = visit(1_000)
    play.post(10, 2, 100, SWORD, [1, 2], dep=100)
    play.add(12, "gold", gold=850)
    assert paid(play) == ["0 posts, 0 equal, 0 different", left_out(1)]
    play.close(13)
    assert paid(play) == ["0 posts, 0 equal, 0 different", left_out(1)]
    play.records[-1]["t"] += 1
    assert paid(play) == [
        "1 posts, 0 equal, 1 different",
        "2 x Sword (item 91): named 2s, paid 1s 50c",
        left_out(0),
    ]


def test_after_gold_that_was_not_told_nobody_knows_what_was_in_the_purse() -> None:
    play = visit(1_000)
    for n, gold in enumerate((None, 800, 700)):
        play.post(10 * n + 10, 1, 100, SWORD, [n], dep=100)
        if gold is not None:
            play.add(10 * n + 11, "gold", gold=gold)
    play.close(60)
    assert paid(play) == ["1 posts, 1 equal, 0 different", left_out(2)]


def test_gold_that_comes_without_a_click_is_what_the_next_post_begins_with() -> None:
    play = visit(1_000)
    for n, gold in enumerate((900, 5_000, 4_900)):
        if n != 1:
            play.post(10 * n + 10, 1, 100, SWORD, [n], dep=100)
        play.add(10 * n + 11, "gold", gold=gold)
    play.close(60)
    assert paid(play) == ["2 posts, 2 equal, 0 different", left_out(0)]


def test_a_post_that_was_refused_and_one_that_was_not_recorded() -> None:
    """As many ids as pieces, but one is that of the post nobody knows."""
    play = visit(1_000)
    play.post(10, 1, 100, SWORD, [1], dep=100)
    play.post(11, 1, 100, SWORD, dep=100)
    play.add(11, "post_no")
    play.add(12, "post_ok", id=2)
    play.add(12, "gold", gold=200)
    play.close(20)
    assert paid(play) == ["0 posts, 0 equal, 0 different", left_out(2)]


@pytest.mark.parametrize("first", ["gold", "post_ok"])
def test_an_id_without_a_post(first: str) -> None:
    """What that one cost nobody knows, so nothing is said until there was a pause."""
    play = visit(1_000)
    answers: list[tuple[str, dict[str, int]]] = [("post_ok", {"id": 2}), ("gold", {"gold": 650})]
    for kind, data in sorted(answers, key=lambda x: x[0] != first):
        play.add(10, kind, **data)
    for t, number, gold in ((11, 3, 550), (20, 4, 450)):
        play.post(t, 1, 100, SWORD, [number], dep=100)
        play.add(t, "gold", gold=gold)
    play.close(30)
    assert paid(play) == ["1 posts, 1 equal, 0 different", left_out(1)]


def test_the_gold_of_an_earlier_visit_is_not_that_before_a_post() -> None:
    """Between two visits the player goes to a merchant, or the game has crashed."""
    play = visit(1_000)
    play.post(10, 1, 100, SWORD, [1], dep=100)
    play.open(100)
    play.records[-1]["gold"] = 5_000
    play.post(110, 1, 100, SWORD, [2], dep=100)
    play.add(111, "gold", gold=4_900)
    play.close(120)
    assert paid(play) == ["1 posts, 1 equal, 0 different", left_out(1)]


# --- from the database ---------------------------------------------------------------------


@pytest.mark.db
def test_the_database_gives_the_gold_and_the_price_of_linen_cloth(db: psycopg.Connection) -> None:
    """The import has no use for either."""
    migrate(db)
    db.execute(
        "INSERT INTO item (item_id, name, vendor_sell) VALUES (%s, 'Linen Cloth', 13)", (LINEN,)
    )
    one, two = visit(1_000), Play(HOUR, BERT, db="BBBB0001")
    for t in (10, 20):
        one.post(t, 1, 100, SWORD, [t], dep=100)
        one.add(t + 1, "gold", gold=1_000 - 10 * t)
    one.close(30)
    two.open(HOUR)
    two.add(HOUR + 1, "gold", gold=5)
    with db.transaction():
        store.save(db, 1, parts(one, two), NOW)
        store.set_include(db, 1, BERT, False)
        source = store.load(db, 1, NOW)
        whole = deposits.load(db, 1, source)
    expected = World(one).source()
    assert whole.records == expected.records
    assert whole.catalogue.vendor_sell == {LINEN: 13}
    assert replace(whole, records=source.records, catalogue=source.catalogue) == source
    db.execute("UPDATE item SET vendor_sell = NULL")
    db.execute("UPDATE addon_record SET payload = NULL WHERE kind = 'gold'")
    assert deposits.load(db, 1, source) == source
