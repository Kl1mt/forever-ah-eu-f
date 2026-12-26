"""P18: what `fah addon-check` prints (spec 13 section 7)."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from itertools import takewhile
from pathlib import Path
from typing import Any

import polars as pl
import psycopg
import pytest

from fah import cli
from fah.addon import archive, delay, deposits, store
from fah.addon.booking import book, defaults, review
from fah.addon.chunks import KINDS, NEEDED, read_parts
from fah.addon.interpret import interpret
from fah.addon.model import DAY, Source
from fah.addon.report import NOTHING, counts, describe, head, lists, source_of, verdict
from fah.collector.archive import archive_root, write_norm
from fah.db import users
from fah.db.migrate import migrate
from fah.ledger import store as ledger
from fah.pipeline.normalize import NORM_SCHEMA
from tests.addon.records import (
    AGILITY,
    ALDA,
    BAG,
    BERT,
    BOLT,
    CATALOGUE,
    CLOTH,
    HEALING,
    HOUR,
    LEATHER,
    NOW,
    ORK,
    SCALE,
    SWORD,
    T0,
    THREAD,
    TUNIC,
    Play,
    World,
    called,
    link,
    parts,
    saved,
    trade,
)

SENDER: dict[str, Any] = {"from": "Alliance Auction House"}  # `from` cannot be an argument's name
BOOTY_BAY = {"npc": 15677, "maps": (1434, 1415)}
NOWHERE = {"npc": 1, "maps": None}  # neither auctioneer nor map tell the house
ENDED = "ended with no letter yet"


def file(*plays: Play, now: int = NOW) -> Source:
    """What the report makes of a saved file with these sessions."""
    return source_of(parts(*plays), now)


def listed(*plays: Play) -> list[str]:
    source = file(*plays)
    return list(lists(source, interpret(source)))


def under(title: str, *plays: Play) -> list[str]:
    """The lines under a title, without time and character."""
    lines = listed(*plays)
    begin = next(i for i, line in enumerate(lines) if line.startswith(f"{title}: "))
    block = takewhile(lambda line: line.startswith("  "), lines[begin + 1 :])
    return [line.split(": ", 1)[1] for line in block]


def counted(source: Source) -> list[str]:
    return list(counts(source, interpret(source)))


def behind(source: Source, *heads: str) -> list[str]:
    """What stands behind these heads in the counts."""
    lines = [line.split(": ", 1) for line in counted(source)]
    return [line[1] for head in heads for line in lines if line[0] == head]


def visit(**place: Any) -> Play:
    play = Play()
    play.open(0, **place)
    return play


def evening() -> Play:
    """Three purchases, six auctions, two sales and two auctions that ended without a buyer."""
    play = visit()
    play.buy(10, 10, 9_500)
    play.buy(60, 20, 6_000, LEATHER)
    play.bid(100, 7, 45_000, 45_000, TUNIC, bonus=AGILITY)
    play.post(200, 20, 2_000, BOLT, [801], dep=900)
    play.post(230, 5, 5_000, BAG, range(802, 807), dep=50)
    play.close(300)
    play.won(400, 13, 10, 9_500, **SENDER)
    play.won(400, 63, 5, 1_500, LEATHER, **SENDER)
    play.sold(3 * HOUR, 2 * HOUR, 8, 16_000, item=BOLT, **SENDER)
    play.sold(3 * HOUR, 2 * HOUR, 1, 5_000, item=BAG, **SENDER)
    for _ in range(2):
        play.back(DAY + HOUR, DAY + 231, 1, BAG)
    play.add(DAY + 2 * HOUR, "end")
    return play


# --- a file, record by record --------------------------------------------------------------


def test_the_sessions_of_two_computers_with_their_gaps() -> None:
    """The later sessions come first in the file, and of two only the next one says something."""
    first, third, fifth = Play(), Play(3_700), Play(7_300)
    first.open(0)
    first.close(10)
    first.open(20)
    del first.records[1]
    third.header |= {"prev": T0 + 3_607, "prev_n": 4}
    third.close(3_700)
    fifth.header |= {"prev": T0 + 7_208, "prev_n": 2}
    fifth.add(7_300, "error", text="Gürtel")
    other = Play(0, BERT, db="BBBB0001")  # it began in the same second
    other.close(5)
    other.add(6, "strange")
    found = read_parts(saved(fifth, third, first, other), NOW)
    assert list(describe(found, records=True)) == [
        "parts: 2 read, 0 damaged; addon 1.0",
        "records: 5; skipped: 1 unknown kind",
        "kinds: 2 open, 2 close, 1 error",
        "file AAAA0001: 3 sessions",
        "  2026-12-28 18:00:00  character 1 (Alliance, enUS): 2 records, 1 missing",
        "  2026-12-28 19:01:40  character 1 (Alliance, enUS): 1 records",
        "  2026-12-28 20:01:40  character 1 (Alliance, enUS): 1 records",
        "  2026-12-28 19:00:07  a session without any record here: 4 missing",
        "  2026-12-28 20:00:08  a session without any record here: 2 missing",
        "file BBBB0001: 1 sessions",
        "  2026-12-28 18:00:00  character 2 (Alliance, enUS): 1 records",
        f"2026-12-28 18:00:00  {T0}-1     open      npc=8670 maps=[1453, 1415] gold=0",
        f"2026-12-28 18:00:20  {T0}-3     open      npc=8670 maps=[1453, 1415] gold=0",
        f"2026-12-28 19:01:40  {T0 + 3_700}-1     close",
        f'2026-12-28 20:01:40  {T0 + 7_300}-1     error     text="Gürtel"',
        f"2026-12-28 18:00:05  {T0}-1     close",
    ]


def test_the_versions_of_the_addon() -> None:
    found = [*parts(Play()), *parts(Play(db="BBBB0001")), *parts(Play(db="CCCC0001"))]
    for part, version in zip(found, ("1.2", "1.0", "1.1"), strict=True):
        part.version = version
    assert next(describe(found)) == "parts: 3 read, 0 damaged; addon 1.0, 1.1, 1.2"
    assert list(describe([None])) == [
        "parts: 0 read, 1 damaged; addon -",
        "records: 0; skipped: none",
        "kinds: none",
    ]


# --- the lists -----------------------------------------------------------------------------


def test_an_evening_as_the_user_compares_it_with_the_letters() -> None:
    assert listed(evening()) == [
        "all times are UTC",
        "purchases: 3",
        "  2026-12-28 18:00:12  character 1: 10 x Cloth (item 1), 95s, Alliance,"
        " live and in letters",
        "  2026-12-28 18:01:02  character 1: 20 x Leather (item 2), 60s, Alliance,"
        " live and partly in letters",
        "  2026-12-28 18:01:41  character 1: 1 x Tunic of Agility (item 9809), 4g 50s,"
        " Alliance, live and in no letter yet",
        "postings: 6",
        "  2026-12-28 18:03:21  character 1: 20 x Bolt (item 5), at 20s, Alliance, 24 h,"
        f" deposit 9s, {ENDED} (12 left)",
        "  2026-12-28 18:03:51  character 1: 2 times 1 x Bag (item 3), at 50s, Alliance,"
        f" 24 h, deposit 50c, {ENDED}",
        "  2026-12-28 18:03:51  character 1: 2 times 1 x Bag (item 3), at 50s, Alliance,"
        " 24 h, deposit 50c, expired",
        "  2026-12-28 18:03:51  character 1: 1 x Bag (item 3), at 50s, Alliance, 24 h,"
        " deposit 50c, sold",
        "sales: 2",
        "  2026-12-28 20:00:00  character 1: 1 x Bag (item 3), 50s, Alliance, cut 2s 50c",
        "  2026-12-28 20:00:00  character 1: 8 x Bolt (item 5), 1g 60s, Alliance, cut 8s",
        "lost deposits: 2",
        *["  2026-12-29 18:03:51  character 1: 1 x Bag (item 3), 50c, Alliance"] * 2,
    ]


def test_a_file_without_trades() -> None:
    assert listed(visit()) == [
        "all times are UTC",
        "purchases: 0",
        "postings: 0",
        "sales: 0",
        "lost deposits: 0",
    ]


def test_a_purchase_from_letters_alone() -> None:
    play = Play()
    play.won(HOUR, 60, 1, 45_000, SWORD)
    play.won(HOUR, 60, 5, 500, CLOTH, **SENDER)
    assert under("purchases", play) == [
        "1 x Sword (item 91), 4g 50s, house not known, in letters alone",
        "5 x Cloth (item 1), 5s, Alliance, in letters alone",
    ]


def no_quote(play: Play) -> None:
    play.add(10, "buy", item=CLOTH, qty=5)
    play.add(11, "buy_yes", item=CLOTH, qty=5)
    play.add(12, "buy_ok")


def no_answer(play: Play) -> None:
    play.add(10, "buy", item=CLOTH, qty=5)
    play.add(10, "quote", total=4_500)
    play.add(11, "buy_yes", item=CLOTH, qty=5)


@pytest.mark.parametrize(
    ("title", "write", "line"),
    [
        ("purchases", no_quote, "5 x item 1, without a quote"),
        ("purchases", no_answer, "5 x item 1, 45s, without an answer"),
        (
            "purchases",
            lambda play: play.letter(400, 13, what="won", part=1),
            "? x item not known, taken before the game had loaded it",
        ),
        (
            "sales",
            lambda play: play.letter(400, 13, what="sold", part=1),
            "? x item not known, taken before the game had loaded it",
        ),
        (
            "sales",
            lambda play: play.letter(
                400, 13, what=None, type="seller_temp_invoice", name="Cloth", count=5, bid=4_500
            ),
            "5 x Cloth (item not known), 45s, not paid out yet",
        ),
        (
            "lost deposits",
            lambda play: play.back(DAY, HOUR, 5, BAG),
            "5 x Bag (item 3), deposit not known",
        ),
    ],
)
def test_what_is_not_booked_has_its_reason(title: str, write: Any, line: str) -> None:
    play = visit()
    write(play)
    assert under(title, play) == [line]


def test_goods_whose_link_says_nothing() -> None:
    """The tool cannot tell which variant it is, so nothing is booked."""
    play = visit()
    goods = {"item": SWORD, "link": "no item string", "name": "Sword"}
    play.add(10, "bid", id=7, amount=900, buyout=900, **goods)
    play.add(11, "bid_ok", id=7)
    assert under("purchases", play) == ["1 x Sword (item not known), 9s, item not known"]


def test_the_name_of_a_sale_is_looked_for_in_the_whole_file() -> None:
    play, other = Play(), Play(9, BERT, db="BBBB0001")
    play.sold(HOUR, 60, 12, 2_400, item=LEATHER)
    assert under("sales", play) == ["12 x Leather (item not known), 24s, Alliance, cut 1s 20c"]
    other.won(HOUR, 60, 1, 10, LEATHER)
    assert under("sales", play, other) == ["12 x Leather (item 2), 24s, Alliance, cut 1s 20c"]


def test_two_suffixes_of_an_item_keep_their_names() -> None:
    play = Play()
    play.won(HOUR, 60, 1, 500, TUNIC, bonus=AGILITY)
    play.won(HOUR, 70, 1, 600, TUNIC, bonus=HEALING)
    play.sold(HOUR, 80, 1, 900, item=TUNIC, bonus=HEALING)
    assert [line.split(",")[0] for line in under("purchases", play)] == [
        "1 x Tunic of Agility (item 9809)",
        "1 x Tunic of Healing (item 9809)",
    ]
    assert under("sales", play) == ["1 x Tunic of Healing (item 9809), 9s, Alliance, cut 45c"]


def test_what_a_posting_asked_for() -> None:
    play = visit()
    play.post(10, 1, 900, TUNIC, [1], bonus=AGILITY, dur=1, dep=7)
    play.post(20, 1, 900, TUNIC, [2], bonus=AGILITY, dur=2, dep=None, bid=700)
    play.post(30, 1, None, TUNIC, [3], bonus=AGILITY, bid=700)
    play.post(40, 1, None, TUNIC, [4], bonus=AGILITY)
    assert [
        line.removeprefix("1 x Tunic of Agility (item 9809), ") for line in under("postings", play)
    ] == [
        f"at 9s, Alliance, 2 h, deposit 7c, {ENDED}",
        f"from 7s, at 9s, Alliance, 8 h, deposit ?, {ENDED}",
        f"from 7s, without a buyout, Alliance, 24 h, deposit 0c, {ENDED}",
        f"at ?, Alliance, 24 h, deposit 0c, {ENDED}",
    ]


def test_a_posting_that_did_not_get_all_of_its_ids() -> None:
    play = visit()
    play.post(10, 5, 5_000, BAG, [1, 2])
    play.add(12, "post_no")  # after two of five pieces
    play.post(100, 20, 2_000, BOLT)
    play.post(200, 1, 900, SWORD, bid=700)
    play.add(201, "refused", code=10)
    assert "postings: 7" in listed(play)
    assert under("postings", play) == [
        "3 times 1 x Bag (item 3), at 50s, refused",
        f"2 times 1 x Bag (item 3), at 50s, Alliance, 24 h, deposit 0c, {ENDED}",
        "20 x Bolt (item 5), at 20s, without an id",
        "1 x Sword (item 91), from 7s, at 9s, refused",
    ]


def test_an_auction_whose_post_nobody_recorded() -> None:
    play = visit()
    play.own(10, 5, 7, 1_000, 3_600, LEATHER)
    play.add(20, "post_ok", id=6, unit=300, item=CLOTH, link=link(CLOTH), name="Cloth")
    play.buy(100, 1, 900)  # says that cloth is a commodity: then nobody knows how many
    assert under("postings", play) == [
        f"7 x Leather (item 2), at 10s, Alliance, posted without a record, deposit ?, {ENDED}",
        f"? x Cloth (item 1), at 3s, Alliance, posted without a record, deposit ?, {ENDED}",
    ]


def test_an_auction_that_was_seen_outside_of_any_visit() -> None:
    """The record of the opening was lost."""
    play = Play()
    play.own(10, 5, 7, 1_000, 3_600, LEATHER)
    assert under("postings", play) == [
        "7 x Leather (item 2), at 10s, house not known, posted without a record, deposit ?,"
        f" {ENDED}"
    ]


def test_an_auction_that_was_cancelled() -> None:
    play = visit()
    play.post(10, 3, 5_000, BAG, [1, 2, 3], dep=50)
    play.post(20, 20, 2_000, BOLT, [4], dep=900)
    for auction in (1, 2, 4):
        play.add(100, "cancel", id=auction)
    play.add(101, "gone", id=4)
    play.back(500, 101, 1, BAG, what="cancelled")
    play.sold(HOUR, 90, 1, 5_000, item=BAG, **SENDER)
    play.sold(HOUR, 90, 8, 16_000, item=BOLT, **SENDER)
    assert sorted(line.split(", ")[-1] for line in under("postings", play)) == [
        "cancelled",
        "cancelled (12 left)",
        ENDED,
        "sold",
    ]


def test_a_cancellation_that_the_server_refused() -> None:
    """Without its answer and without a letter the auction runs on. What the game says of an auction
    before the click is about a part of it that was sold."""
    play = visit()
    play.post(10, 20, 2_000, BOLT, [4])
    play.add(90, "gone", id=4)
    play.add(100, "cancel", id=4)
    assert counted(file(play, now=T0 + HOUR))[5] == "own auctions, 24 h: 1 running"
    play.add(101, "gone", id=4)
    assert counted(file(play, now=T0 + HOUR))[5] == "own auctions, 24 h: 1 cancelled"


@pytest.mark.parametrize(
    ("sold", "outcome"), [(1, f"{ENDED} (19 left)"), (19, f"{ENDED} (1 left)"), (20, "sold")]
)
def test_what_is_left_of_an_auction(sold: int, outcome: str) -> None:
    play = visit()
    play.post(10, 20, 2_000, BOLT, [4])
    play.sold(HOUR, 90, sold, 2_000 * sold, item=BOLT, **SENDER)
    assert [line.split(", ")[-1] for line in under("postings", play)] == [outcome]


def test_an_auction_runs_until_its_end() -> None:
    """After that nothing is up any more, whatever letters are missing."""
    play = visit()
    play.post(10, 1, 5_000, BAG, [1], dur=1)
    for now, outcome in ((2 * HOUR + 10, "running"), (2 * HOUR + 11, ENDED)):
        source = file(play, now=T0 + now)
        assert counted(source)[5] == f"own auctions, 2 h: 1 {outcome}"
        assert any(line.endswith(f", {outcome}") for line in lists(source, interpret(source)))


def test_equal_postings_of_one_visit_are_one_line() -> None:
    play = visit()
    play.post(10, 2, 5_000, BAG, [1, 2])
    play.post(60, 1, 5_000, BAG, [3])
    play.close(70)
    play.open(HOUR)
    play.post(HOUR + 10, 2, 5_000, BAG, [4, 5])
    line = f"1 x Bag (item 3), at 50s, Alliance, 24 h, deposit 0c, {ENDED}"
    assert [text for text in listed(play) if "Bag" in text] == [
        f"  2026-12-28 18:00:11  character 1: 3 times {line}",
        f"  2026-12-28 19:00:11  character 1: 2 times {line}",
    ]


def test_the_characters_of_a_file_together() -> None:
    alda, bert, ork = visit(), Play(100, BERT), Play(200, ORK)
    bert.open(100)
    ork.open(200)
    alda.buy(500, 1, 100)
    bert.buy(300, 1, 100)
    ork.buy(400, 1, 100)
    lines = [text for text in listed(alda, bert, ork) if "Cloth" in text or "item 1" in text]
    end = "1 x item 1, 1s, {}, live and in no letter yet"
    assert lines == [
        f"  2026-12-28 18:05:02  character 2: {end.format('Alliance')}",
        f"  2026-12-28 18:06:42  character 3: {end.format('Horde')}",
        f"  2026-12-28 18:08:22  character 1: {end.format('Alliance')}",
    ]


def test_crafts_and_merchants_are_not_listed() -> None:
    play = Play()
    play.recipe(10, 100, BAG, 1, [(CLOTH, 6)])
    play.cast(20, 100, 1)
    play.shop(200, (SWORD, -1, 5_000, 0, 0))
    assert listed(play) == listed(visit())


# --- a file as the import reads it ---------------------------------------------------------


def test_what_two_parts_hold_counts_once() -> None:
    play = evening()
    once, twice = file(play), source_of(parts(play) + parts(play), NOW)
    assert once == twice and len(once.records[ALDA]) == len(play.records)


def test_every_character_of_the_file_counts_and_nothing_is_booked() -> None:
    """The import refuses the first one. Here the user wants to see what the addon saw."""
    other = Play(0, BERT, region="US", hc=1)
    nobody = Play(9, "Player-1-0000000D", faction="Neutral")
    for play in (other, nobody):
        play.open(0)
    source = source_of(parts(other, Play(3, ORK), nobody), NOW)
    assert {guid: (who.home, who.include) for guid, who in source.characters.items()} == {
        BERT: (111, True),
        ORK: (114, True),
    }
    assert source.now == NOW and source.asks_house
    assert not (source.since or source.decisions or source.links or source.trades)


def test_the_newest_header_tells_the_home_of_the_character() -> None:
    old, new = Play(0), Play(9, faction="Horde")
    for play in (new, old):
        play.add(10, "end")
    source = source_of(parts(new, old), NOW)
    assert source.characters[ALDA].home == 114
    assert [r.session for r in source.records[ALDA]] == [T0, T0 + 9]


def test_a_character_has_a_number_and_no_name() -> None:
    """The user shows the output to others. The first session decides, whatever file it is in, and
    whoever the import would refuse has a number too."""
    late, nobody, early = Play(50), Play(9, BERT, faction="Neutral"), Play(3, ORK, db="BBBB0001")
    for play in (late, nobody, early):
        play.buy(100, 1, 100)
        play.look(200, gold=5)
    sources = parts(late, nobody, early)
    named = [line.split(":")[2][4:] for line in describe(sources) if "enUS" in line]
    assert named == [
        "character 2 (Neutral, enUS)",
        "character 3 (Alliance, enUS)",
        "character 1 (Horde, enUS)",
    ]
    held = [line for line in describe(sources) if line.startswith("holds")]
    assert [line.split(":")[0] for line in held] == [
        "holds character 3",
        "holds character 2",
        "holds character 1",
    ]
    lines = [line for line in listed(late, nobody, early) if "1 x item 1" in line]
    assert [line[23:34] for line in lines] == ["character 1", "character 3"]


@pytest.mark.parametrize(
    ("later", "purchases"),
    [
        ({"prev": True}, 2),
        ({}, 1),  # an older file was put back
        ({"db": "BBBB0001"}, 1),  # another computer
    ],
)
def test_equal_letters_of_sessions_that_know_each_other_are_two(
    later: dict[str, Any], purchases: int
) -> None:
    """Else they are one letter that was seen twice."""
    one = Play()
    one.won(60, 0, 5, 500)
    two = Play(HOUR, **later | ({"prev": one} if "prev" in later else {}))
    two.won(HOUR + 60, 0, 5, 500)
    assert len(under("purchases", one, two)) == purchases


def test_every_item_of_the_records_is_known_by_its_variant() -> None:
    play = Play()
    play.add(0, "own", id=1, sold=0, qty=1, item=TUNIC, link=link(TUNIC, AGILITY))
    play.add(1, "own", id=2, sold=0, qty=1, item=TUNIC, link=link(TUNIC, HEALING))
    play.add(2, "own", id=3, sold=0, qty=1, item=TUNIC, link=link(TUNIC, AGILITY))
    play.shop(100, (SWORD, -1, 5_000, 0, 0))
    play.recipe(110, 100, None, None, [(THREAD, 1)])
    play.add(111, "made", item=SCALE, qty=1, back=[[LEATHER, 1], [None, 1]])
    play.back(120, 0, 1, BOLT)
    play.letter(130, 0, what="won", goods=[(BAG, 1), (CLOTH, 1)])
    known = file(play).catalogue
    assert sorted(known.skus) == [
        *((item, "") for item in (CLOTH, LEATHER, BAG, SCALE, BOLT, THREAD, SWORD)),
        (TUNIC, AGILITY),
        (TUNIC, HEALING),
    ]
    assert {known.items[sku]: item for (item, _), sku in known.skus.items()} == {
        item: item for item, _ in known.skus
    }
    assert len(set(known.skus.values())) == 9


def test_a_commodity_has_no_variants() -> None:
    """The game counts its units together, whatever its link says."""
    odd = {"item": CLOTH, "link": link(CLOTH, AGILITY), "name": "Cloth"}
    alone, bought, sold = Play(), Play(), Play()
    for play in (alone, bought, sold):
        play.add(0, "own", id=1, sold=0, qty=1, **odd)
    bought.buy(10, 1, 100)
    sold.add(10, "post", com=1, qty=1, unit=1, item=CLOTH)
    assert [*file(alone).catalogue.skus] == [(CLOTH, AGILITY)]
    assert [*file(bought).catalogue.skus] == [*file(sold).catalogue.skus] == [(CLOTH, "")]


# --- the counts ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("equal", "different", "said"),
    [
        (2, 0, "2 equal, 0 different"),
        (0, 1, "0 equal, 1 different"),
        (0, 0, "nothing to compare"),
    ],
)
def test_two_zeros_are_no_result(equal: int, different: int, said: str) -> None:
    assert verdict(equal, different) == said


def test_the_counts_of_an_evening() -> None:
    assert counted(file(evening())) == [
        "characters: 1; others, whose records do not count here: 0",
        "purchases: 1 live and in letters, 1 live and partly in letters,"
        " 1 live and in no letter yet",
        "posts: 2 with all ids",
        "  of several pieces: 1 with all ids",
        "  ids: 6, without a post: 0, up to 10 s after the window had closed: 0",
        f"own auctions, 24 h: 3 {ENDED}, 2 expired, 1 sold",
        "cancellations: none",
        "houses of visits: 1 Alliance",
        "houses of letters: 4 by the sender, 2 by the auction or the visit",
        "senders of invoices that are none of the houses: none",
        "sessions: 1 with an end, 0 without",
        "prices of merchants against the item data: nothing to compare; without a price there: 0",
        "errors, at most 20 a session: 0",
    ]


def test_what_the_report_about_stored_records_rests_on() -> None:
    """The user has switched a character off, or the import has refused it: then a purchase or a
    posting that is not here was perhaps its own. A visit to a merchant is one record."""
    one, off, refused = visit(), Play(HOUR, BERT), Play(2 * HOUR, "Player-1-0000000D")
    one.shop(100, (SWORD, -1, 5_000, 0, 0), (BAG, -2, 30, 0, 0))
    for play in (off, refused):
        play.open(2 * HOUR)
    world = World(one, off, refused, Play(3 * HOUR, ORK))  # the last one did nothing
    world.characters[BERT] = replace(world.characters[BERT], include=False)
    source = world.source()
    del source.characters["Player-1-0000000D"], source.records["Player-1-0000000D"]
    assert list(head(source, 7)) == [
        "records: 2, 2026-12-28 18:00:00 to 2026-12-28 18:01:40 UTC; missing: 7"
    ]
    assert counted(source)[0] == "characters: 1; others, whose records do not count here: 2"


def test_purchases_seen_live_against_letters() -> None:
    play = visit()
    no_quote(play)
    play.buy(100, 1, 100, LEATHER)
    play.buy(200, 2, 200, LEATHER)
    play.won(HOUR, 60, 1, 45_000, SWORD)
    assert behind(file(play), "purchases") == [
        "2 live and in no letter yet, 1 in letters alone, 1 without a quote"
    ]


@pytest.mark.parametrize(
    ("units", "total", "result"),
    [
        (10, 900, "live and in letters"),
        (10, 901, "live and in letters that say otherwise"),
        (12, 1_080, "live and in letters that say otherwise"),  # some were not seen
    ],
)
def test_letters_against_what_the_game_had_named(units: int, total: int, result: str) -> None:
    """The entry has the total of the letters. So only here it shows that it is another one."""
    play = visit()
    play.buy(10, 4, 360)
    play.buy(60, 6, 540)
    play.won(400, 63, units, total, **SENDER)
    assert behind(file(play), "purchases") == [f"1 {result}"]
    assert under("purchases", play)[0].endswith(f", {result}")


def test_a_bid_below_the_buyout_is_won_by_letter_alone() -> None:
    """Nobody needs to look for a purchase that the addon had missed. The bid of another character
    explains nothing."""
    play, other = visit(), Play(5, BERT)
    play.add(10, "bid", id=7, amount=900, buyout=5_000, item=BAG, link=link(BAG))
    play.add(20, "bid", id=8, amount=700, item=BAG, link=link(BAG))  # no buyout
    for who in (play, other):
        for total in (700, 701, 900):
            who.won(DAY, HOUR, 1, total, BAG, **SENDER)
    assert behind(file(play, other), "purchases") == ["4 in letters alone, 2 won with a bid"]
    assert sorted(line.split(", ")[-1] for line in under("purchases", play)) == [
        "in letters alone",
        "won with a bid",
        "won with a bid",
    ]


@pytest.mark.parametrize(
    ("bid", "buyout", "came", "result"),
    [
        (10, 901, (HOUR, 2 * HOUR), "1 won with a bid, 1 in letters alone"),
        (HOUR + 1, 901, (HOUR, HOUR - 1), "2 in letters alone"),
        (10, 900, (HOUR, 2 * HOUR), "2 in letters alone"),  # it buys at once, or not at all
    ],
)
def test_a_bid_wins_once_and_later(
    bid: int, buyout: int, came: tuple[int, int], result: str
) -> None:
    play = visit()
    play.add(bid, "bid", id=7, amount=900, buyout=buyout, item=BAG, link=link(BAG))
    for moment in came:
        play.won(DAY, moment, 1, 900, BAG, **SENDER)
    assert behind(file(play), "purchases") == [result]


def test_posts_with_and_without_an_id() -> None:
    """Whether every piece gets one [A5] only the posts of several pieces tell."""
    play = visit()
    play.post(10, 5, 100, CLOTH, [1])  # a commodity is one auction
    play.post(20, 3, 200, BAG, [2, 3, 4])
    play.post(30, 3, 300, BAG, [5, 6])
    play.post(100, 1, 400, SWORD)
    play.post(200, 1, 500, SWORD)
    play.add(201, "refused", code=10)
    play.post(300, 1, 600, SWORD)
    play.add(300, "post_ask")  # never confirmed: nothing was posted
    lines = counted(file(play))
    assert lines[2:4] == [
        "posts: 2 with all ids, 1 with some ids, 1 without an id, 1 refused",
        "  of several pieces: 1 with all ids, 1 with some ids",
    ]


def test_an_id_that_belongs_to_no_post() -> None:
    """The hook missed it [A2]."""
    play = visit()
    play.add(10, "post_ok", id=1, item=SWORD, link=link(SWORD), unit=100)
    play.post(20, 1, 5_000, BAG, [2])
    end = ", up to 10 s after the window had closed: 0"
    assert counted(file(play))[4] == f"  ids: 2, without a post: 1{end}"


@pytest.mark.parametrize(("moment", "late", "nobody"), [(31, 1, 0), (41, 1, 0), (42, 0, 1)])
def test_an_id_that_comes_after_the_window_has_closed(moment: int, late: int, nobody: int) -> None:
    """Whether the game still sends it when the player closes the window at once [A5]."""
    play = visit()
    play.post(30, 1, 6_000, BAG)
    play.close(31)
    play.add(moment, "post_ok", id=3)
    end = f", up to 10 s after the window had closed: {late}"
    assert counted(file(play))[4] == f"  ids: 1, without a post: {nobody}{end}"
    play.open(50)
    play.post(51, 1, 6_000, BAG, [4])
    assert counted(file(play))[4] == f"  ids: 2, without a post: {nobody}{end}"


def test_an_id_of_the_next_visit_is_not_late() -> None:
    play = visit()
    play.close(30)
    play.open(33)
    play.post(34, 1, 6_000, BAG, [4])
    end = ", up to 10 s after the window had closed: 0"
    assert counted(file(play))[4] == f"  ids: 1, without a post: 0{end}"


def test_an_id_of_a_visit_whose_beginning_is_lost_is_not_late() -> None:
    play = visit()
    play.post(30, 1, 6_000, BAG, [3])
    del play.records[0]
    end = ", up to 10 s after the window had closed: 0"
    assert counted(file(play))[4] == f"  ids: 1, without a post: 0{end}"


def test_what_the_game_names_for_a_cancellation() -> None:
    play = visit()
    for number, cost in enumerate((0, 0, 45, None)):
        play.add(10, "cancel", id=number, cost=cost)
    assert behind(file(play), "cancellations") == [
        "2 at no cost, 1 at a cost, 1 at a cost not known"
    ]


def test_own_auctions_by_duration() -> None:
    play = visit()
    for n, hours in enumerate((3, 1, 2), 1):
        play.post(10 * n, 1, 5_000, BAG, [n], dur=hours, dep=50)
    play.own(50, 9, 1, 700, 3_600, SWORD)
    play.back(DAY, 2 * HOUR + 21, 1, BAG)
    play.sold(DAY, 6 * HOUR, 1, 700, item=SWORD, **SENDER)
    for kind in ("cancel", "gone"):
        play.add(60, kind, id=3)
    heads = ["posted without a record", "2 h", "8 h", "24 h"]
    assert [line for line in counted(file(play)) if line.startswith("own")] == [
        f"own auctions, {head}: 1 {what}"
        for head, what in zip(heads, ["sold", "expired", "cancelled", ENDED], strict=True)
    ]


def test_the_houses_of_visits() -> None:
    play = visit()
    for t, place in ((100, BOOTY_BAY), (200, NOWHERE), (300, BOOTY_BAY)):
        play.open(t, **place)
    assert behind(file(play), "houses of visits") == ["2 Blackwater, 1 Alliance, 1 house not known"]


def test_by_which_rule_a_letter_got_its_house() -> None:
    play = visit()
    play.post(10, 2, 5_000, BAG, [1, 2], dep=50)
    play.post(20, 1, 9_000, SWORD, [3], dep=0)
    play.buy(30, 5, 500)
    play.close(100)
    play.won(HOUR, 33, 5, 500)  # by the visit
    play.back(DAY, HOUR, 1, BAG)  # by the auction
    play.back(DAY, HOUR, 1, SWORD)  # no deposit was lost: nobody needs its house
    play.sold(DAY, HOUR, 1, 5_000, item=BAG)  # by the cut
    play.sold(DAY, HOUR, 1, 77, item=LEATHER, **SENDER)
    play.won(DAY, HOUR, 1, 45_000, SWORD, **{"from": "Somebody's Auction House"})
    assert behind(file(play), "houses of letters") == [
        "2 by the auction or the visit, 1 not needed, 1 by the cut, 1 by the sender, 1 not known"
    ]


def test_the_senders_that_no_house_is_known_by() -> None:
    """A letter without an invoice can come from a player, whose name nobody else should read."""
    play = visit()
    play.sold(DAY, HOUR, 1, 5_000, item=BAG)
    play.sold(DAY, HOUR, 1, 77, item=LEATHER, **SENDER)
    play.won(DAY, HOUR, 1, 45_000, SWORD, **{"from": "Somebody's Auction House"})
    play.back(DAY, HOUR, 1, BAG, **{"from": "Fremder Spieler"})
    play.back(DAY, HOUR, 1, SWORD)
    assert behind(file(play), "senders of invoices that are none of the houses") == [
        "1 without a name, 1 Somebody's Auction House"
    ]


def test_a_sale_whose_item_is_asked_for_can_have_its_house() -> None:
    """Its cut is too small to tell it, and the auctions that it can be of are in one house."""
    play = visit()
    for number, bonus in ((1, AGILITY), (2, HEALING)):
        goods = {"item": TUNIC, "link": link(TUNIC, bonus), "name": "Tunic"}
        play.add(10, "own", id=number, sold=0, qty=1, price=10, left=DAY, **goods)
    play.sold(DAY, HOUR, 1, 10, 0, name="Tunic")
    assert under("sales", play) == ["1 x Tunic (item not known), 10c, Alliance, cut 0c"]
    assert behind(file(play), "houses of letters") == ["1 by the auction or the visit"]


def test_sessions_that_ended_and_sessions_that_did_not() -> None:
    one = Play()
    one.add(10, "end")
    two = Play(100, prev=one)
    two.open(100)
    other = Play(100, BERT, db="BBBB0001")
    other.add(110, "end")
    assert behind(file(one, two, other), "sessions") == ["2 with an end, 1 without"]


def test_prices_of_merchants_against_the_item_data() -> None:
    """A price can be of an earlier visit, but some merchant has paid it."""
    play = Play()
    play.shop(100, (SWORD, -1, 4_800, 0, 0), (BAG, -2, 30, 0, 0))
    play.shop(300, (SWORD, 0, 4_800, 0, 0), (CLOTH, 5, 0, 20, 1))
    play.shop(500, (SWORD, -1, 5_000, 0, 0))
    play.shop(700, (SWORD, -1, 0, 0, 0))  # left the bags, and nobody paid for it
    known = World(play).source()  # a sword is worth 5,000, the others are not known
    head = "prices of merchants against the item data"
    assert counted(known)[-3:] == [
        f"{head}: 1 equal, 1 different; without a price there: 1",
        "  item 91: 48s, in the item data 50s",
        "errors, at most 20 a session: 0",
    ]
    catalogue = replace(CATALOGUE, vendor_sell={SWORD: 5_001, BAG: 31})
    assert counted(World(play, catalogue=catalogue).source())[-5:] == [
        f"{head}: 0 equal, 3 different; without a price there: 0",
        "  item 3: 30c, in the item data 31c",
        "  item 91: 48s, in the item data 50s 1c",
        "  item 91: 50s, in the item data 50s 1c",
        "errors, at most 20 a session: 0",
    ]
    assert behind(file(play), head) == ["nothing to compare; without a price there: 3"]


def test_the_errors_of_the_addon() -> None:
    play = Play()
    for text in ("rare", "often", "often"):
        play.add(10, "error", where="letters", text=text)
    play.add(20, "error")
    assert counted(file(play))[-4:] == [
        "errors, at most 20 a session: 4",
        "  2 x letters: often",
        "  1 x letters: rare",
        "  1 x ?: ?",
    ]


def test_at_most_thirty_lines_below_a_count() -> None:
    play = Play()
    for n in range(32):
        play.add(10, "error", where="letters", text=str(n))
    assert counted(file(play))[-2:] == ["  1 x letters: 29", "  and 2 more"]
    items = range(1_000, 1_031)
    play.shop(100, *((item, -1, 7, 0, 0) for item in items))
    catalogue = replace(CATALOGUE, vendor_sell=dict.fromkeys(items, 8))
    lines = counted(World(play, catalogue=catalogue).source())
    text = "0 equal, 31 different; without a price there: 0"
    at = lines.index(f"prices of merchants against the item data: {text}")
    assert lines[at + 30 : at + 33] == [
        "  item 1029: 7c, in the item data 8c",
        "  and 1 more",
        "errors, at most 20 a session: 32",
    ]


# --- any field may be missing --------------------------------------------------------------


def everything() -> Play:
    """Records of every kind that the report reads, with every field that they can have."""
    play = evening()
    t = DAY + 3 * HOUR
    play.open(t, probe=[1, 2, 3], fac="Alliance")
    play.post(t + 1, 5, 900, CLOTH, [9], bid=5)
    play.add(t + 2, "post_ask")
    play.post(t + 3, 5, 900, CLOTH, bid=5, kind="post_yes")
    play.own(t + 4, 9, 5, 900, 60, CLOTH, bid=5)
    play.add(t + 5, "refused", code=10)
    play.sold(t + 6, HOUR, 1, 900, buyout=1, dep=5, part=1, **SENDER)
    play.shop(t + 90, (SWORD, -1, 5_000, 0, 0))
    play.recipe(t + 91, 100, BAG, 1, [(CLOTH, 6)])
    play.cast(t + 92, 100)
    goods = {"item": BAG, "link": link(BAG), "back": [[CLOTH, 1]], "op": 1}
    play.add(t + 93, "made", qty=1, ench=0, extra=0, **goods)
    play.add(t + 94, "error", where="here", text="that")
    return play


def fields() -> set[tuple[str, str]]:
    """Every field of these records that may be missing."""
    known = {(kind, field) for kind, names in KINDS.items() for field in names}
    needed = {(kind, field) for kind, names in NEEDED.items() for field in names}
    kinds = {r["k"] for r in everything().records}
    return {(kind, field) for kind, field in known - needed if kind in kinds}


def test_the_records_have_every_field_that_may_be_missing() -> None:
    assert fields() <= {(r["k"], field) for r in everything().records for field in r}


@pytest.mark.parametrize(("kind", "field"), sorted(fields()))
def test_any_field_may_be_missing(kind: str, field: str) -> None:
    play = everything()
    for r in play.records:
        if r["k"] == kind:
            r.pop(field, None)
    assert listed(play) and report(file(play))


def test_goods_of_which_the_game_told_nothing() -> None:
    play = visit()
    nothing = [None] * 4
    play.add(10, "letter", what="won", type="buyer", seen=T0 + 10, left=30, att=[nothing])
    play.add(20, "recipe", spell=1, need=[[None, None]])
    play.add(30, "shop", rise=0, fall=0, after=1, rows=[[None] * 6], **{"from": T0 + 25})
    assert len(listed(play)) == 6 and len(file(play).catalogue.skus) == 0


# --- the command ---------------------------------------------------------------------------


Run = Callable[..., tuple[int, list[str], str]]


@pytest.fixture
def check(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> Run:
    """Runs the command: its exit code, the lines it prints and what it says of an error."""
    monkeypatch.setattr("fah.cli.time.time", lambda: float(NOW))
    monkeypatch.setattr("os.nice", lambda _: 0)  # it would last until the end of the tests

    def run(*args: str) -> tuple[int, list[str], str]:
        code = cli.main(["addon-check", *args])
        said = capsys.readouterr()
        return code, said.out.splitlines(), said.err

    return run


def written(path: Path, data: bytes) -> str:
    path.write_bytes(data)
    return str(path)


def test_a_file_needs_no_database(
    check: Run, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    path = written(tmp_path / "saved.lua", saved(evening()) + b'"FAHT1!damaged",')
    code, lines, _ = check("--file", path)
    source = file(evening())
    found = interpret(source)
    assert code == 0 and lines == [
        "parts: 1 read, 1 damaged; addon 1.0",
        *list(describe(parts(evening())))[1:],
        *lists(source, found),
        *counts(source, found),
        *deposits.lines(source),
    ]
    assert len(check("--file", path, "--records")[1]) == len(lines) + len(evening().records)


def undecided() -> Play:
    """The game has not told the faction, so the import would refuse the character."""
    play = Play(faction="Neutral")
    play.open(0)
    return play


@pytest.mark.parametrize("data", [b'"FAHT1!damaged",', saved(Play()), saved(undecided())])
def test_a_file_without_anything_to_report(check: Run, tmp_path: Path, data: bytes) -> None:
    """A page of zeros would read like a result."""
    code, lines, _ = check("--file", written(tmp_path / "saved.lua", data))
    assert code == 0 and lines[0].startswith("parts: ") and lines[-1] == NOTHING
    assert "all times are UTC" not in lines


def test_the_output_names_neither_the_character_nor_the_file(check: Run, tmp_path: Path) -> None:
    play = everything()
    play.look(2 * DAY, gold=5, bags=[(BAG, 1)])
    path = written(tmp_path / "saved.lua", saved(play))
    text = "\n".join(check("--file", path, "--records")[1])
    assert "character 1" in text and '"Alliance Auction House"' in text
    assert not re.search(r"Player-|Beispiel|saved\.lua", text)


def test_a_file_that_is_not_there(check: Run, tmp_path: Path) -> None:
    """The path is not repeated: in the game's folder it names the account."""
    said = check("--file", str(tmp_path / "saved.lua"))
    assert said == (1, [], "addon-check: No such file or directory\n")


def test_a_name_cannot_talk_to_the_terminal(check: Run, tmp_path: Path) -> None:
    play = Play()
    play.won(HOUR, 60, 1, 500, name="Clo\x1b[2Jth\n", goods=[])
    _, lines, _ = check("--file", written(tmp_path / "saved.lua", saved(play)))
    assert sum("Clo?[2Jth?" in line for line in lines) == 1


def test_a_character_whose_sessions_are_gone_is_not_named_by_its_guid() -> None:
    play = Play()
    play.look(0, gold=5)
    [part] = parts(play)
    part.states[BERT] = part.states.pop(ALDA)
    [line] = [line for line in describe([part]) if line.startswith("holds")]
    assert line.startswith("holds a character without a session here: gold at ")


def test_a_file_without_a_name(check: Run) -> None:
    """A variable of the shell that is empty. The records of the server are something else."""
    assert check("--file", "") == (1, [], "addon-check: Is a directory\n")


def test_the_records_of_a_user_are_not_printed(check: Run) -> None:
    """The option would do nothing without a word."""
    text = "addon-check: --records prints the records of a file: name it with --file\n"
    assert check("--records") == (1, [], text)


def test_a_file_or_a_user() -> None:
    with pytest.raises(SystemExit):
        cli.main(["addon-check", "--file", "saved.lua", "--user", "bob"])


@pytest.fixture
def tables(
    db: psycopg.Connection, db_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Any:
    """The database that the command finds, with the items of the tests and a second user, and an
    empty archive."""
    migrate(db)
    users.create_user(db, "Bob", "")
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    for (number, bonus), sku in CATALOGUE.skus.items():
        name, commodity = called(number, bonus), number in CATALOGUE.commodities
        db.execute(
            "INSERT INTO item (item_id, name, is_commodity) VALUES (%s, %s, %s)"
            " ON CONFLICT DO NOTHING",
            (number, name, commodity),
        )
        db.execute(
            "INSERT INTO sku (sku_id, item_id, bonus_key) VALUES (%s, %s, %s)",
            (sku, number, bonus),
        )
    return db


def upload(db: psycopg.Connection, uid: int, *plays: Play) -> None:
    with db.transaction():
        store.save(db, uid, parts(*plays), NOW)


def report(source: Source) -> list[str]:
    """What the command says about these records without an archive, a snapshot or a plan."""
    found = interpret(source)
    return [
        *head(source, 0),
        *counts(source, found),
        *deposits.lines(source),
        *archive.lines(source, found, Path("nowhere")),
        *delay.lines(source, found, delay.Seen({}, {})),
    ]


@pytest.mark.db
def test_the_report_is_about_the_records_and_not_about_what_is_open(
    check: Run, tables: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unknown house is one, also when the user does not trade on Blackwater, and two purchases
    are two, also when the user has logged them as one. What is too old to be booked counts too."""
    ledger.change(tables, 1, add=[ledger.NewTrade(trade(0, 2 * DAY, "buy", 7, 700, sku=SCALE))])
    one = evening()
    two = Play(2 * DAY, prev=one)
    two.won(2 * DAY + 60, 2 * DAY - HOUR, 1, 45_000, SWORD)
    two.open(2 * DAY)
    two.buy(2 * DAY + 10, 3, 300, SCALE)
    two.buy(2 * DAY + 20, 4, 400, SCALE)
    upload(tables, 1, one, two)
    first = check()
    assert first == (0, report(file(one, two)), "")
    assert any(line.endswith("the visit, 1 not known") for line in first[1])
    with tables.transaction():
        source = store.load(tables, 1, NOW)
        opened = review(source, interpret(source))
        assert store.apply(tables, 1, source, book(opened, defaults(opened.found))) == 1
        assert not interpret(store.load(tables, 1, NOW)).proposals
    assert check() == first
    monkeypatch.setattr("fah.cli.time.time", lambda: float(NOW + 100 * DAY))
    assert check() == first


@pytest.mark.db
def test_whose_records_are_counted(check: Run, tables: psycopg.Connection) -> None:
    assert check() == (1, [], "addon-check: no user has uploaded records of the addon\n")
    upload(tables, 2, evening())
    assert check()[1] == report(file(evening()))
    for name in ("admin", "nobody"):
        text = "addon-check: no user of this name has uploaded records of the addon\n"
        assert check("--user", name) == (1, [], text)
    other = Play(guid=BERT)
    other.open(0)
    upload(tables, 1, other)
    text = "addon-check: several users have records of the addon; name one: --user NAME\n"
    assert check() == (1, [], text)
    assert check("--user", "bob")[1] == report(file(evening()))
    assert check("--user", "admin")[1] == report(file(other))


@pytest.mark.db
def test_a_user_without_anything_to_report(check: Run, tables: psycopg.Connection) -> None:
    upload(tables, 1, evening())
    assert store.set_include(tables, 1, ALDA, include=False)
    assert check() == (0, [NOTHING], "")


@pytest.mark.db
def test_the_first_line_tells_what_is_missing(check: Run, tables: psycopg.Connection) -> None:
    play = everything()
    del play.records[3:5]
    upload(tables, 1, play)
    code, lines, _ = check()
    assert code == 0 and lines[0].endswith(" UTC; missing: 2")
    assert not re.search(r"Player-|Beispiel", "\n".join(lines))


@pytest.mark.db
def test_the_command_only_reads(
    check: Run, tables: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The database itself refuses every change."""

    def change(conn: psycopg.Connection, uid: int) -> None:
        conn.execute("DELETE FROM addon_record WHERE user_id = %s", (uid,))

    upload(tables, 1, evening())
    monkeypatch.setattr(delay, "load", change)
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        check()


@pytest.mark.db
def test_what_only_the_server_can_say(
    check: Run, tables: psycopg.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Vendor prices, the archive, the snapshots and the plan of a booked purchase. Five more
    purchases have no plan. The collector and the API come first."""
    play = visit(probe=[650, 2_600, 7_800])
    play.records[0]["gold"] = 100_000
    for n in range(6):
        play.buy(10 + 60 * n, 10 + n, 9_000)
    for t, auction in ((400, 901), (500, 902)):
        play.post(t, 1, 9_500, SWORD, [auction], dep=3_000)
    play.add(501, "gold", gold=40_000)
    play.close(600)
    upload(tables, 1, play)
    tables.execute("UPDATE item SET vendor_sell = 5000 WHERE item_id = %s", (SWORD,))
    tables.execute("INSERT INTO item (item_id, name, vendor_sell) VALUES (2589, 'Linen Cloth', 13)")
    at = datetime.fromtimestamp(T0, UTC)
    tables.execute(
        "INSERT INTO snapshot (house_id, kind, ts, fetched_at, processed_at)"
        " VALUES (111, 'commodities', %s, %s, now())",
        (at, at),
    )
    for t, rows in ((0, []), (HOUR, [(901, SWORD, "", 1, 9_500, None, 3, "")])):
        frame = pl.DataFrame(rows, schema=NORM_SCHEMA, orient="row")
        when = datetime.fromtimestamp(T0 + t, UTC)
        write_norm(archive_root(tmp_path), 111, "auctions", when, frame)
    with tables.transaction():
        source = store.load(tables, 1, NOW)
        opened = review(source, interpret(source))
        store.apply(tables, 1, source, book(opened, defaults(opened.found)))
        tables.execute(
            "INSERT INTO trade_advice (trade_id, user_id, opp_id, strategy, snapshot_ts, qty,"
            " buy_cost, exp_profit, cons_profit)"
            " SELECT trade_id, 1, 1, 'flip', %s, 1, 1, 1, 1 FROM trade WHERE qty = 10",
            (at,),
        )
    nice: list[int] = []
    monkeypatch.setattr("os.nice", nice.append)
    code, lines, _ = check()
    assert code == 0 and nice == [19]
    assert lines[1 + len(counted(source)) :] == [
        "deposits, Alliance, 24 h: 2 equal",
        "deposits not compared with the formula: none",
        "posts of several pieces, each of them rounded by itself: nothing to compare",
        "deposit of 1,000 Linen Cloth, Alliance: 2 h 6s 50c, 8 h 26s, 24 h 78s;"
        " equal to the formula of a faction house; visits: 1",
        "gold paid at each visit, purse against records: 1 equal, 0 different",
        "  not compared: none",
        "own auctions in the snapshots, Alliance: 1 as posted",
        "bonus ids of own auctions: nothing to compare",
        "own auctions not looked for in the snapshots: 1 too new",
        "time from the snapshot of the plan to the purchase: too few purchases (1)",
        "time from the newest snapshot to any other purchase: 5 purchases, a quarter within"
        " 2 min, half within 3 min, three quarters within 4 min, the longest 5 min",
        "  not compared: none",
    ]
