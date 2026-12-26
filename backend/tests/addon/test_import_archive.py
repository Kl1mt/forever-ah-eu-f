"""P18: the own auctions in the tool's snapshots (spec 13 section 7, "Report")."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from fah.addon import archive
from fah.addon.chunks import MAX_NUMBER
from fah.addon.interpret import interpret
from fah.addon.model import DAY
from fah.collector.archive import list_snapshots, write_norm
from fah.pipeline.normalize import NORM_SCHEMA
from tests.addon.records import (
    AGILITY,
    BAG,
    BOLT,
    HEALING,
    HOUR,
    LEATHER,
    ORK,
    SWORD,
    T0,
    TUNIC,
    Play,
    World,
    link,
)

# A row of a snapshot: auction, item, units, price of one, bonus ids
type Row = tuple[int, int, int, int | None, str]
THE_BAG: Row = (7, BAG, 1, 5_000, "")
BOOTY_BAY: dict[str, Any] = {"npc": 15677, "maps": (1434, 1415)}
SENDER: dict[str, Any] = {"from": "Alliance Auction House"}


def snapshot(root: Path, t: int, *rows: Row, house: int = 111, kind: str = "auctions") -> Path:
    """The file of a snapshot `t` seconds after `T0`, with these auctions and one of others."""
    table = [(a, i, bonus, n, unit, None, 3, "") for a, i, n, unit, bonus in rows]
    table.append((900_000, 700, "", 1, 100, None, 3, ""))
    frame = pl.DataFrame(table, schema=NORM_SCHEMA, orient="row")
    return write_norm(root, house, kind, datetime.fromtimestamp(T0 + t, UTC), frame)


def hourly(root: Path, *hours: Sequence[Row], **stream: Any) -> list[Path]:
    """A snapshot a minute before every full hour with these rows; the first was before all
    posts and has none."""
    return [snapshot(root, HOUR * n - 60, *rows, **stream) for n, rows in enumerate(((), *hours))]


def bag(**place: Any) -> Play:
    """The post of one bag, which became auction 7."""
    play = Play()
    play.open(0, **place)
    play.post(10, 1, 5_000, BAG, [7], dep=50)
    return play


def told(root: Path, *plays: Play) -> list[str]:
    source = World(*plays).source()
    return list(archive.lines(source, interpret(source), root))


def alliance(root: Path, *plays: Play) -> list[str]:
    """What is said about the auctions in the house of the Alliance."""
    head, *rest = told(root, *plays)
    assert rest[-2:] == [NONE[1], NONE[2]]
    return [head.removeprefix("own auctions in the snapshots, Alliance: "), *rest[:-2]]


def left_out(root: Path, *plays: Play) -> str:
    """Why the only auctions were not looked for."""
    head, bonus, last = told(root, *plays)
    assert [head, bonus] == NONE[:2]
    return last.removeprefix("own auctions not looked for in the snapshots: ")


NONE = [
    "own auctions in the snapshots: nothing to compare",
    "bonus ids of own auctions: nothing to compare",
    "own auctions not looked for in the snapshots: none",
]
PERHAPS = "not there and perhaps sold before"
UNSOLD = "not there though it came back unsold"


# --- found ---------------------------------------------------------------------------------


def test_auctions_that_the_api_lists_as_the_addon_saw_them(tmp_path: Path) -> None:
    """Commodities have a list of their own, and there are no bonus ids in it. The game does not
    need to have named the goods with the id."""
    play = bag()
    play.post(20, 20, 2_000, BOLT, [1], bonus=AGILITY)
    play.post(30, 2, 90_000, TUNIC, [2, 3], bonus=HEALING, named=False)
    tunics: list[Row] = [(n, TUNIC, 1, 90_000, HEALING) for n in (2, 3)]
    hourly(tmp_path, [(1, BOLT, 20, 2_000, "")], kind="commodities")
    hourly(tmp_path, [THE_BAG, *tunics])
    assert told(tmp_path, play) == [
        "own auctions in the snapshots, Alliance: 4 as posted",
        "bonus ids of own auctions: 2 equal, 0 different",
        NONE[2],
    ]


@pytest.mark.parametrize("n", [1, 2, 3])
def test_the_first_of_three_snapshots_that_has_it_counts(tmp_path: Path, n: int) -> None:
    before: list[Sequence[Row]] = [()] * (n - 1)
    hourly(tmp_path, *before, [(7, BAG, 1, 5_001, "")], [(7, BAG, 1, 9_999, "")])
    assert alliance(tmp_path, bag()) == [
        "1 different",
        f"  auction 7 (item 3), 2026-12-28 {17 + n}:59:00 UTC: price 50s, there 50s 1c",
    ]


def test_a_snapshot_from_before_the_post_cannot_show_it(tmp_path: Path) -> None:
    """The API's time is that of its list. One of the same second does not count either."""
    for t in (0, 11):
        snapshot(tmp_path, t, (7, BAG, 1, 9_999, ""))
    snapshot(tmp_path, 12, THE_BAG)
    assert alliance(tmp_path, bag()) == ["1 as posted"]


@pytest.mark.parametrize(
    ("row", "bonus", "text"),
    [
        ((7, SWORD, 1, 5_000, AGILITY), "nothing to compare", "item 9809, there 91"),
        ((7, TUNIC, 1, 5_000, HEALING), "0 equal, 1 different", "bonus ids 12728, there 12735"),
        ((7, TUNIC, 1, 5_000, ""), "0 equal, 1 different", "bonus ids 12728, there none"),
        ((7, TUNIC, 2, 5_000, AGILITY), "1 equal, 0 different", "units 1, there 2"),
        ((7, TUNIC, 1, 50_000, AGILITY), "1 equal, 0 different", "price 50s, there 5g"),
        ((7, TUNIC, 1, None, AGILITY), "1 equal, 0 different", "price 50s, there none"),
    ],
)
def test_what_the_api_says_otherwise(tmp_path: Path, row: Row, bonus: str, text: str) -> None:
    play = Play()
    play.open(0)
    play.post(10, 1, 5_000, TUNIC, [7], bonus=AGILITY)
    hourly(tmp_path, [row])
    assert told(tmp_path, play) == [
        "own auctions in the snapshots, Alliance: 1 different",
        f"  auction 7 (item 9809), 2026-12-28 18:59:00 UTC: {text}",
        f"bonus ids of own auctions: {bonus}",
        NONE[2],
    ]


def test_bonus_ids_that_only_the_api_has(tmp_path: Path) -> None:
    hourly(tmp_path, [(7, BAG, 1, 5_000, HEALING)])
    assert told(tmp_path, bag())[1:3] == [
        "  auction 7 (item 3), 2026-12-28 18:59:00 UTC: bonus ids none, there 12735",
        "bonus ids of own auctions: 0 equal, 1 different",
    ]


def test_all_that_is_different_stands_in_one_line(tmp_path: Path) -> None:
    hourly(tmp_path, [(7, SWORD, 3, None, HEALING)], house=117)
    assert told(tmp_path, bag(**BOOTY_BAY))[:2] == [
        "own auctions in the snapshots, Blackwater: 1 different",
        "  auction 7 (item 3), 2026-12-28 18:59:00 UTC: item 3, there 91;"
        " bonus ids none, there 12735; units 1, there 3; price 50s, there none",
    ]


def test_at_most_thirty_differences(tmp_path: Path) -> None:
    play = Play()
    play.open(0)
    play.post(10, 32, 5_000, BAG, range(1, 33))
    hourly(tmp_path, [(n, BAG, 1, 5_001, "") for n in range(1, 33)])
    lines = alliance(tmp_path, play)
    assert lines[0] == "32 different"
    assert lines[30].startswith("  auction 30 ") and lines[31:] == ["  and 2 more"]


def test_units_that_somebody_bought_before_the_snapshot(tmp_path: Path) -> None:
    """That is no difference. With more units than were posted it is another auction."""
    play = Play()
    play.open(0)
    for n in (1, 2, 3):
        play.post(60 * n, 20, 2_000 + n, BOLT, [n])
    rows: list[Row] = [(1, BOLT, 1, 2_001, ""), (2, BOLT, 21, 2_002, ""), (3, BOLT, 20, 2_003, "")]
    hourly(tmp_path, rows, kind="commodities")
    assert alliance(tmp_path, play) == [
        "1 with fewer units, 1 perhaps of another post, 1 as posted",
        "  auction 2 (item 5), 2026-12-28 18:59:00 UTC: units 20, there 21",
    ]


def test_ids_that_the_import_gave_to_the_wrong_one_of_two_quick_posts(tmp_path: Path) -> None:
    """The game names no post with an id, and the client can know nothing about it at that moment.
    What the API lists is right then, and the bonus ids prove nothing."""
    play = Play()
    play.open(0)
    play.post(10, 1, 90_000, TUNIC, bonus=AGILITY)
    play.post(10, 1, 90_000, TUNIC, bonus=HEALING)
    for number in (2, 1):
        play.add(11, "post_ok", id=number)
    play.post(200, 20, 2_000, BOLT)
    play.post(200, 30, 2_000, BOLT)
    for number in (4, 3):
        play.add(201, "post_ok", id=number)
    play.own(210, 4, 30, 2_000, DAY, BOLT)  # the import looks at the price, which is the same
    hourly(tmp_path, [(1, TUNIC, 1, 90_000, AGILITY), (2, TUNIC, 1, 90_000, HEALING)])
    bolts: list[Row] = [(3, BOLT, 20, 2_000, ""), (4, BOLT, 30, 2_000, "")]
    hourly(tmp_path, bolts, kind="commodities")
    # auction 3 has fewer units than the 30 that the import takes it for
    assert alliance(tmp_path, play) == [
        "3 perhaps of another post, 1 with fewer units",
        "  auction 1 (item 9809), 2026-12-28 18:59:00 UTC: bonus ids 12735, there 12728",
        "  auction 2 (item 9809), 2026-12-28 18:59:00 UTC: bonus ids 12728, there 12735",
        "  auction 4 (item 5), 2026-12-28 18:59:00 UTC: units 20, there 30",
    ]


def test_ids_of_two_quick_posts_that_stand_in_different_lists(tmp_path: Path) -> None:
    """Both came back, and neither is in the list of the goods that the import takes it for. That
    is no news about the API either."""
    play = Play()
    play.open(0)
    play.post(10, 1, 5_000, BAG, dep=50)
    play.post(10, 20, 2_000, BOLT, dep=900)
    for number in (2, 1):
        play.add(11, "post_ok", id=number)
    play.back(DAY + HOUR, DAY + 11, 1, BAG)
    play.back(DAY + HOUR, DAY + 11, 20, BOLT)
    hourly(tmp_path, *[[(1, BAG, 1, 5_000, "")]] * 3)
    hourly(tmp_path, *[[(2, BOLT, 20, 2_000, "")]] * 3, kind="commodities")
    assert alliance(tmp_path, play) == [
        "2 perhaps of another post",
        "  auction 2 (item 3), posted 2026-12-28 18:00:11 UTC: not there",
        "  auction 1 (item 5), posted 2026-12-28 18:00:11 UTC: not there",
    ]


@pytest.mark.parametrize("told_by", ["post_ok", "own"])
def test_goods_that_the_game_named_with_the_id(tmp_path: Path, told_by: str) -> None:
    """Then nothing was guessed. A sold row names the total of a sale."""
    play = Play()
    play.open(0)
    play.post(10, 2, 5_000, BAG, [7, 8], named=told_by == "post_ok")
    if told_by == "own":
        play.own(20, 7, 1, 5_000, DAY, BAG)
        play.own(20, 7, 1, 777, HOUR, BAG, sold=1)
    hourly(tmp_path, [(7, BAG, 1, 6_000, ""), (8, BAG, 1, 6_000, "")])
    lines = alliance(tmp_path, play)
    if told_by == "own":
        assert lines[0] == "1 different, 1 perhaps of another post"
    else:
        assert lines[0] == "2 different"
    assert lines[1:] == [
        f"  auction {n} (item 3), 2026-12-28 18:59:00 UTC: price 50s, there 60s" for n in (7, 8)
    ]


def test_the_price_that_comes_with_the_id_of_a_stack(tmp_path: Path) -> None:
    """Nobody has seen yet whether it is that of one unit or of all of them. The list of the own
    auctions names that of one [A9]."""
    play = Play()
    play.open(0)
    for number, total in ((7, 40_000), (8, 60_000)):
        play.post(10 * number, 20, total // 20, BOLT)
        goods = {"item": BOLT, "link": link(BOLT), "unit": total}
        play.add(10 * number + 1, "post_ok", id=number, **goods)
    hourly(tmp_path, [(7, BOLT, 20, 2_000, ""), (8, BOLT, 20, 2_999, "")], kind="commodities")
    line = "  auction 8 (item 5), 2026-12-28 18:59:00 UTC: price 30s, there 29s 99c"
    assert alliance(tmp_path, play) == ["1 as posted, 1 perhaps of another post", line]
    play.own(100, 8, 20, 3_000, DAY, BOLT)
    assert alliance(tmp_path, play) == ["1 as posted, 1 different", line]


def test_an_id_that_the_import_took_for_that_of_another_post(tmp_path: Path) -> None:
    """The second tunic was posted past the hook, and a bag still waited for its id. The first one
    was sold at once. The letter that brings back the second seems to be about the first."""
    play = Play()
    play.open(0)
    play.post(10, 1, 90_000, TUNIC, [7], bonus=AGILITY, dep=50)
    play.post(12, 1, 5_000, BAG)
    play.add(13, "post_ok", id=8, item=TUNIC, link=link(TUNIC, AGILITY), unit=80_000)
    play.sold(2 * HOUR, HOUR + 60, 1, 90_000, item=TUNIC, bonus=AGILITY, **SENDER)
    play.back(DAY + HOUR, DAY + 13, 1, TUNIC, bonus=AGILITY)
    hourly(tmp_path, [(8, TUNIC, 1, 80_000, AGILITY)], (), ())
    head, *_, last = told(tmp_path, play)
    assert head == f"own auctions in the snapshots, Alliance: 1 {PERHAPS}"
    assert last == "own auctions not looked for in the snapshots: 1 taken for another post"


# --- not found -----------------------------------------------------------------------------


def test_after_three_snapshots_nobody_looks_any_more(tmp_path: Path) -> None:
    hourly(tmp_path, (), (), (), [THE_BAG])
    assert alliance(tmp_path, bag()) == [f"1 {PERHAPS}"]


def test_an_auction_that_was_up_all_the_time_and_that_no_snapshot_has(tmp_path: Path) -> None:
    """That speaks against the ids or the house. One of which nobody knows the end was perhaps
    sold at once."""
    play = bag()
    play.post(20, 1, 6_000, SWORD, [8])
    play.post(30, 1, 7_000, TUNIC, [9], bonus=AGILITY)
    for kind in ("cancel", "gone"):
        play.add(3 * HOUR, kind, id=8)
    play.back(3 * HOUR + 60, 3 * HOUR + 1, 1, SWORD, what="cancelled")
    play.back(DAY + HOUR, DAY + 11, 1, BAG)
    hourly(tmp_path, (), (), ())
    assert alliance(tmp_path, play) == [
        f"2 {UNSOLD}, 1 {PERHAPS}",
        "  auction 7 (item 3), posted 2026-12-28 18:00:11 UTC: not there",
        "  auction 8 (item 91), posted 2026-12-28 18:00:21 UTC: not there",
    ]


@pytest.mark.parametrize(
    ("item", "price", "result"),
    [
        (BAG, 5_000, f"2 {PERHAPS}"),
        (BAG, 5_001, f"2 {PERHAPS}"),
        (SWORD, 5_000, f"1 {UNSOLD}, 1 {PERHAPS}"),
    ],
)
def test_letters_do_not_say_which_of_several_alike_was_sold(
    tmp_path: Path, item: int, price: int, result: str
) -> None:
    """The import takes one of them, and it can be the other. A letter that brings goods back does
    not name their price either."""
    play = bag()
    play.post(20, 1, price, item, [8], dep=50)
    play.sold(2 * HOUR, HOUR + 60, 1, price, item=item, **SENDER)
    play.back(DAY + HOUR, DAY + 11, 1, BAG)
    hourly(tmp_path, (), (), ())
    assert alliance(tmp_path, play)[0] == result


@pytest.mark.parametrize("known", [False, True])
def test_the_letter_can_be_about_an_auction_that_nobody_looks_for(
    tmp_path: Path, known: bool
) -> None:
    """Then the other one was sold. Of the second one the addon could not tell what it was, or it
    did not see the post."""
    play = bag()
    if known:
        play.own(20, 8, 1, 5_000, DAY, BAG)
    else:
        play.add(20, "post", qty=1, unit=5_000, dur=3)
        play.add(21, "post_ok", id=8)
    play.back(DAY + HOUR, DAY + 11, 1, BAG)
    hourly(tmp_path, (), (), ())
    assert told(tmp_path, play)[0] == f"own auctions in the snapshots, Alliance: 1 {PERHAPS}"


@pytest.mark.parametrize(
    "stream", [{"house": 114}, {"house": 117}, {"house": 111, "kind": "commodities"}]
)
def test_the_auctions_of_another_house_do_not_count(tmp_path: Path, stream: Any) -> None:
    hourly(tmp_path, (), (), ())
    hourly(tmp_path, [THE_BAG], **stream)
    assert alliance(tmp_path, bag()) == [f"1 {PERHAPS}"]


def test_every_house_has_a_line_of_its_own(tmp_path: Path) -> None:
    """The house is that of the visit. When it was taken for the wrong one, the ids of the others
    are right all the same."""
    ork, booty_bay = Play(1, ORK, db="BBBB0001"), Play(2, ORK, db="CCCC0001")
    for play, number, place in ((ork, 8, {}), (booty_bay, 9, BOOTY_BAY)):
        play.open(5, **place)
        play.post(20, 1, 5_000, BAG, [number])
    hourly(tmp_path, [THE_BAG])
    hourly(tmp_path, [(8, BAG, 1, 5_000, "")], house=114)
    hourly(tmp_path, (), (), (), house=117)
    assert told(tmp_path, bag(), ork, booty_bay) == [
        "own auctions in the snapshots, Alliance: 1 as posted",
        "own auctions in the snapshots, Horde: 1 as posted",
        f"own auctions in the snapshots, Blackwater: 1 {PERHAPS}",
        *NONE[1:],
    ]


# --- what the archive cannot tell ----------------------------------------------------------


def test_a_post_that_is_too_new_for_three_snapshots(tmp_path: Path) -> None:
    """The first ones may have been made before it, so nothing is said yet. It counts when it was
    found."""
    hourly(tmp_path, ())
    assert left_out(tmp_path, bag()) == "1 too new"
    hourly(tmp_path, (), ())
    assert left_out(tmp_path, bag()) == "1 too new"
    late = Play(3 * HOUR)
    late.open(3 * HOUR)
    late.post(3 * HOUR + 10, 1, 5_000, BAG, [8])  # after the newest snapshot
    assert left_out(tmp_path, late) == "1 too new"
    hourly(tmp_path, (), [THE_BAG])
    assert alliance(tmp_path, bag()) == ["1 as posted"]


NO_TIME = "1 without two snapshots of that time"


def test_a_post_from_before_the_archive(tmp_path: Path) -> None:
    """Whether the first snapshot after it had shown it nobody knows any more."""
    for n in range(1, 6):
        snapshot(tmp_path, n * HOUR, THE_BAG)
    assert left_out(tmp_path, bag()) == NO_TIME
    assert left_out(tmp_path / "nothing", bag()) == NO_TIME


@pytest.mark.parametrize(("seen", "result"), [(1, NO_TIME), (2, f"1 {UNSOLD}")])
@pytest.mark.parametrize("how", ["cancel", "end"])
def test_an_auction_that_was_up_for_so_many_snapshots(
    tmp_path: Path, how: str, seen: int, result: str
) -> None:
    """The first one was perhaps being made when it was posted, so alone it proves nothing."""
    play = Play()
    play.open(0)
    play.post(10, 1, 5_000, BAG, [7], dur=1 if how == "end" else 3, dep=50)
    until = 2 * HOUR + 11
    if how == "cancel":
        play.add(until, "cancel", id=7)
        play.add(until, "gone", id=7)
    play.back(3 * HOUR, until, 1, BAG, what="cancelled" if how == "cancel" else "expired")
    for t in (0, *range(until + 1 - seen, until + 6)):  # nobody saw it before
        snapshot(tmp_path, t)
    lines = told(tmp_path, play)
    assert lines[-1 if result == NO_TIME else 0].endswith(f": {result}")


def test_what_nobody_can_look_for(tmp_path: Path) -> None:
    """Without its `post` the units and the price are those of a later look. Of an auction on
    which nobody can do more than bid the archive has only those with a bid."""
    play = Play()
    play.open(0)
    play.own(5, 1, 7, 1_000, DAY, LEATHER)
    play.add(10, "post", qty=1, unit=5, dur=3)
    play.add(11, "post_ok", id=2)
    play.post(12, 1, None, SWORD, [5], bid=700)
    play.close(20)
    play.open(100, npc=1, maps=None)
    play.post(110, 2, 5_000, BAG, [3, 4])
    hourly(tmp_path, *[[(n, BAG, 1, 5_000, "") for n in range(1, 6)]] * 3)
    assert left_out(tmp_path, play) == (
        "2 house not known, 1 posted without a record, 1 item not known, 1 without a buyout"
    )


@pytest.mark.parametrize("text", [None, "no item string"])
def test_goods_whose_link_the_addon_could_not_read(tmp_path: Path, text: str | None) -> None:
    """Nobody knows their bonus ids, so other ones in the API are no news."""
    play = Play()
    play.open(0)
    play.post(10, 1, 5_000, TUNIC, [7], bonus=AGILITY)
    play.post(20, 5, 100, BOLT, [8])
    for r in play.records[1:]:
        r["link"] = text
    hourly(tmp_path, [(7, TUNIC, 1, 5_000, HEALING)])
    hourly(tmp_path, [(8, BOLT, 5, 100, "")], kind="commodities")
    assert told(tmp_path, play) == [
        "own auctions in the snapshots, Alliance: 1 as posted",
        NONE[1],
        "own auctions not looked for in the snapshots: 1 item not known",
    ]


# --- the files -----------------------------------------------------------------------------


def damaged(path: Path) -> None:
    path.write_bytes(path.read_bytes()[:-9])


def flipped(path: Path) -> None:
    """Every byte of the end, where the file says what is in it."""
    data = path.read_bytes()
    path.write_bytes(data[:-200] + bytes(255 - b for b in data[-200:-8]) + data[-8:])


@pytest.mark.parametrize(
    "harm", [Path.unlink, damaged, flipped, lambda path: path.write_bytes(b"")]
)
def test_a_file_that_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, harm: Any
) -> None:
    """The others still count, and nothing is said about auctions that it may have shown. The
    maintenance may delete a file after the list of them was made."""
    play = bag()
    play.post(20, 1, 6_000, SWORD, [8])
    play.post(HOUR, 1, 7_000, TUNIC, [9], bonus=AGILITY)  # no snapshot has it
    first, *_ = hourly(tmp_path, [THE_BAG], [(8, SWORD, 1, 6_000, "")], (), ())[1:]

    def listing(*args: Any) -> Any:
        found = list_snapshots(*args)
        harm(first)
        return found

    monkeypatch.setattr(archive, "list_snapshots", listing)
    assert told(tmp_path, play) == [
        f"own auctions in the snapshots, Alliance: 1 as posted, 1 {PERHAPS}",
        NONE[1],
        "own auctions not looked for in the snapshots: 1 in a file that cannot be read",
    ]


def test_a_file_that_polars_panics_about(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """One flipped bit is enough for that at times, and it is no `Exception`."""

    def panic(_: Path) -> pl.LazyFrame:
        raise pl.exceptions.PanicException("index out of bounds")

    hourly(tmp_path, [THE_BAG], (), ())
    monkeypatch.setattr(pl, "scan_parquet", panic)
    assert left_out(tmp_path, bag()) == "1 in a file that cannot be read"


def test_every_file_is_read_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """And only for the auctions that wait for it: what it says of the others does not count."""
    play = bag()
    play.post(20, 2, 6_000, SWORD, [8, 9])
    play.close(30)
    play.open(HOUR)
    play.post(HOUR + 10, 1, 5_000, BAG, [10])
    swords: list[Row] = [(n, SWORD, 1, 6_000, "") for n in (8, 9)]
    rows = [*swords, (7, BAG, 1, 9_999, "")]
    paths = hourly(tmp_path, [THE_BAG], rows, [(10, BAG, 1, 5_000, "")], (), ())
    read: Counter[Path] = Counter()

    def scan(path: Path) -> pl.LazyFrame:
        read[path] += 1
        return pl.read_parquet(path).lazy()

    monkeypatch.setattr(pl, "scan_parquet", scan)
    assert alliance(tmp_path, play) == ["4 as posted"]
    assert read == Counter(paths[1:4])


def test_the_largest_number_that_the_reader_lets_through(tmp_path: Path) -> None:
    play = Play()
    play.open(0)
    play.post(10, 1, MAX_NUMBER, BAG, [MAX_NUMBER])
    hourly(tmp_path, [(MAX_NUMBER, BAG, 1, MAX_NUMBER, "")])
    assert alliance(tmp_path, play) == ["1 as posted"]


def test_nothing_was_posted(tmp_path: Path) -> None:
    hourly(tmp_path, [THE_BAG])
    assert told(tmp_path, Play()) == told(tmp_path) == NONE
