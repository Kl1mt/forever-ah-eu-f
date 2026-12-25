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
)

# A row of a snapshot: auction, item, units, price of one, bonus ids
type Row = tuple[int, int, int, int | None, str]
THE_BAG: Row = (7, BAG, 1, 5_000, "")
BOOTY_BAY: dict[str, Any] = {"npc": 15677, "maps": (1434, 1415)}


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
    play.post(10, 1, 5_000, BAG, [7])
    return play


def told(root: Path, *plays: Play) -> list[str]:
    source = World(*plays).source()
    return list(archive.lines(source, interpret(source), root))


def behind(root: Path, *plays: Play) -> dict[str, str]:
    """What stands behind the head of each line."""
    return dict(line.strip().split(": ", 1) for line in told(root, *plays))


NONE = [
    "own auctions in the snapshots: 0 looked for, 0 found, 0 equal in item, bonus ids, units"
    " and price",
    "  with bonus ids: 0",
    "  different: none",
    "  never in a snapshot: none",
    "  not compared: none",
]


# --- found ---------------------------------------------------------------------------------


def test_auctions_that_the_api_lists_as_the_addon_saw_them(tmp_path: Path) -> None:
    """Commodities have a list of their own, and there are no bonus ids in it."""
    play = bag()
    play.post(20, 20, 2_000, BOLT, [1], bonus=AGILITY)
    play.post(30, 2, 90_000, TUNIC, [2, 3], bonus=HEALING)
    play.post(40, 1, None, TUNIC, [4], bonus=AGILITY, bid=700)
    tunics: list[Row] = [(n, TUNIC, 1, 90_000, HEALING) for n in (2, 3)]
    hourly(tmp_path, [(1, BOLT, 20, 2_000, "")], kind="commodities")
    hourly(tmp_path, [THE_BAG, *tunics, (4, TUNIC, 1, None, AGILITY)])
    assert told(tmp_path, play) == [
        "own auctions in the snapshots: 5 looked for, 5 found, 5 equal in item, bonus ids, units"
        " and price",
        "  with bonus ids: 3",
        *NONE[2:],
    ]


@pytest.mark.parametrize("n", [1, 2, 3])
def test_the_first_of_three_snapshots_that_has_it_counts(tmp_path: Path, n: int) -> None:
    before: list[Sequence[Row]] = [()] * (n - 1)
    hourly(tmp_path, *before, [(7, BAG, 1, 5_001, "")], [(7, BAG, 1, 9_999, "")])
    assert told(tmp_path, bag()) == [
        "own auctions in the snapshots: 1 looked for, 1 found, 0 equal in item, bonus ids, units"
        " and price",
        NONE[1],
        "  different: 1 price",
        f"  auction 7 (item 3), Alliance, 2026-12-28 {17 + n}:59:00 UTC: price 50s, there 50s 1c",
        *NONE[3:],
    ]


def test_a_snapshot_from_before_the_post_cannot_show_it(tmp_path: Path) -> None:
    """The API's time is that of its list. One of the same second does not count either."""
    for t in (0, 11):
        snapshot(tmp_path, t, (7, BAG, 1, 9_999, ""))
    snapshot(tmp_path, 12, THE_BAG)
    assert told(tmp_path, bag())[1:] == NONE[1:]


@pytest.mark.parametrize(
    ("row", "field", "text"),
    [
        ((7, SWORD, 1, 5_000, AGILITY), "item", "item 9809, there 91"),
        ((7, TUNIC, 1, 5_000, HEALING), "bonus ids", "bonus ids 12728, there 12735"),
        ((7, TUNIC, 1, 5_000, ""), "bonus ids", "bonus ids 12728, there none"),
        ((7, TUNIC, 2, 5_000, AGILITY), "units", "units 1, there 2"),
        ((7, TUNIC, 1, 50_000, AGILITY), "price", "price 50s, there 5g"),
        ((7, TUNIC, 1, None, AGILITY), "price", "price 50s, there none"),
    ],
)
def test_what_the_api_says_otherwise(tmp_path: Path, row: Row, field: str, text: str) -> None:
    play = Play()
    play.open(0)
    play.post(10, 1, 5_000, TUNIC, [7], bonus=AGILITY)
    hourly(tmp_path, [row])
    lines = told(tmp_path, play)
    assert lines[2:4] == [
        f"  different: 1 {field}",
        f"  auction 7 (item 9809), Alliance, 2026-12-28 18:59:00 UTC: {text}",
    ]


def test_all_that_is_different_stands_in_one_line(tmp_path: Path) -> None:
    hourly(tmp_path, [(7, SWORD, 3, None, HEALING)], house=117)
    lines = told(tmp_path, bag(**BOOTY_BAY))
    assert lines[2:4] == [
        "  different: 1 item, 1 bonus ids, 1 units, 1 price",
        "  auction 7 (item 3), Blackwater, 2026-12-28 18:59:00 UTC: item 3, there 91;"
        " bonus ids none, there 12735; units 1, there 3; price 50s, there none",
    ]


def test_at_most_thirty_differences_and_those_in_units_alone_last(tmp_path: Path) -> None:
    """Of a commodity some units are often sold before the snapshot. That says little."""
    play = Play()
    play.open(0)
    for n in range(1, 33):
        play.post(10 * n, 20, 2_000, BOLT, [n])
    rows: list[Row] = [(n, BOLT, 20 - n % 2, 2_000 + n // 32, "") for n in range(1, 33)]
    hourly(tmp_path, rows, kind="commodities")
    lines = told(tmp_path, play)
    assert lines[2] == "  different: 16 units, 1 price"
    assert lines[3].endswith("UTC: price 20s, there 20s 1c")
    assert len(lines) == 3 + 17 + 2
    many = [(n, BOLT, 19, 2_000 + n // 32, "") for n in range(1, 33)]
    snapshot(tmp_path, HOUR - 60, *many, kind="commodities")
    lines = told(tmp_path, play)
    assert lines[3].endswith("UTC: units 20, there 19; price 20s, there 20s 1c")
    assert lines[32].startswith("  auction 29 ") and lines[33] == "  and 2 more"


@pytest.mark.parametrize("text", [None, "no item string"])
def test_goods_whose_link_the_addon_could_not_read(tmp_path: Path, text: str | None) -> None:
    play = Play()
    play.open(0)
    play.post(10, 1, 5_000, TUNIC, [7], bonus=AGILITY)
    for r in play.records[1:]:
        r["link"] = text
    hourly(tmp_path, [(7, TUNIC, 1, 5_000, HEALING)])
    assert told(tmp_path, play)[1:4] == [
        "  with bonus ids: 1",
        "  different: 1 bonus ids",
        "  auction 7 (item 9809), Alliance, 2026-12-28 18:59:00 UTC: bonus ids none, there 12735",
    ]


# --- not found -----------------------------------------------------------------------------


def test_after_three_snapshots_nobody_looks_any_more(tmp_path: Path) -> None:
    hourly(tmp_path, (), (), (), [THE_BAG])
    assert told(tmp_path, bag()) == [
        "own auctions in the snapshots: 1 looked for, 0 found, 0 equal in item, bonus ids, units"
        " and price",
        *NONE[1:3],
        "  never in a snapshot: 1 open",
        NONE[4],
    ]


def test_what_became_of_those_that_no_snapshot_has(tmp_path: Path) -> None:
    """Sold within the hour is an honest reason."""
    play = bag()
    play.post(20, 1, 6_000, SWORD, [8])
    play.post(30, 1, 6_000, SWORD, [9])
    play.sold(HOUR, 900, 1, 5_000, item=BAG)
    play.add(100, "cancel", id=8)
    hourly(tmp_path, (), (), ())
    assert behind(tmp_path, play)["never in a snapshot"] == "1 sold, 1 cancelled, 1 open"


@pytest.mark.parametrize(
    "stream", [{"house": 114}, {"house": 117}, {"house": 111, "kind": "commodities"}]
)
def test_the_auctions_of_another_house_do_not_count(tmp_path: Path, stream: Any) -> None:
    hourly(tmp_path, (), (), ())
    hourly(tmp_path, [THE_BAG], **stream)
    assert behind(tmp_path, bag())["never in a snapshot"] == "1 open"


def test_the_house_is_that_of_the_visit(tmp_path: Path) -> None:
    other = Play(1, ORK, db="BBBB0001")
    other.open(1)
    other.post(20, 1, 5_000, BAG, [8])
    hourly(tmp_path, [THE_BAG], house=117)
    hourly(tmp_path, [(8, BAG, 1, 5_000, "")], house=114)
    assert "2 looked for, 2 found, 2 equal" in told(tmp_path, bag(**BOOTY_BAY), other)[0]


# --- what the archive cannot tell ----------------------------------------------------------


def test_a_post_that_is_too_new_for_three_snapshots(tmp_path: Path) -> None:
    """The first ones may have been made before it, so nothing is said yet. It counts when it was
    found."""
    hourly(tmp_path, ())
    new = {"not compared": "1 too new", "never in a snapshot": "none"}
    assert behind(tmp_path, bag()).items() >= new.items()
    hourly(tmp_path, (), ())
    assert behind(tmp_path, bag()).items() >= new.items()
    hourly(tmp_path, (), [THE_BAG])
    assert told(tmp_path, bag())[1:] == NONE[1:]
    late = Play(3 * HOUR)
    late.open(3 * HOUR)
    late.post(3 * HOUR + 10, 1, 5_000, BAG, [8])  # after the newest snapshot
    assert behind(tmp_path, late).items() >= new.items()


def test_a_post_from_before_the_archive(tmp_path: Path) -> None:
    """Whether the first snapshot after it had shown it nobody knows any more."""
    snapshot(tmp_path, HOUR, THE_BAG)
    gone = "1 without a snapshot of that time"
    assert behind(tmp_path, bag())["not compared"] == gone
    assert behind(tmp_path / "nothing", bag())["not compared"] == gone


@pytest.mark.parametrize(
    ("back", "line"),
    [
        (2 * HOUR, "never in a snapshot: 1 open"),
        (2 * HOUR + 12, "not compared: 1 without a snapshot of that time"),
    ],
)
def test_an_auction_that_ended_before_the_next_snapshot(
    tmp_path: Path, back: int, line: str
) -> None:
    """While the collector was off nobody saw it, and later it could not be there. The post is
    for two hours."""
    play = Play()
    play.open(0)
    play.post(10, 1, 5_000, BAG, [7], dur=1)
    snapshot(tmp_path, 0)
    for n in range(4):
        snapshot(tmp_path, back + n * HOUR)
    assert f"  {line}" in told(tmp_path, play)


def test_what_nobody_can_look_for(tmp_path: Path) -> None:
    """Without its `post` the units and the price are those of a later look."""
    play = Play()
    play.open(0)
    play.own(5, 1, 7, 1_000, DAY, LEATHER)
    play.add(10, "post", qty=1, unit=5, dur=3)
    play.add(11, "post_ok", id=2)
    play.close(20)
    play.open(100, npc=1, maps=None)
    play.post(110, 2, 5_000, BAG, [3, 4])
    hourly(tmp_path, *[[(n, BAG, 1, 5_000, "") for n in range(1, 5)]] * 3)
    assert told(tmp_path, play) == [
        *NONE[:4],
        "  not compared: 2 house not known, 1 posted without a record, 1 item not known",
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
    first, *_ = hourly(tmp_path, [THE_BAG], [(8, SWORD, 1, 6_000, "")], ())[1:]

    def listing(*args: Any) -> Any:
        found = list_snapshots(*args)
        harm(first)
        return found

    monkeypatch.setattr(archive, "list_snapshots", listing)
    lines = told(tmp_path, play)
    assert "1 looked for, 1 found, 1 equal" in lines[0]
    assert lines[-1] == "  not compared: 1 in a file that cannot be read"


def test_a_file_that_polars_panics_about(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """One flipped bit is enough for that at times, and it is no `Exception`."""

    def panic(_: Path) -> pl.LazyFrame:
        raise pl.exceptions.PanicException("index out of bounds")

    hourly(tmp_path, [THE_BAG], (), ())
    monkeypatch.setattr(pl, "scan_parquet", panic)
    assert behind(tmp_path, bag())["not compared"] == "1 in a file that cannot be read"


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
    assert "4 looked for, 4 found, 4 equal" in told(tmp_path, play)[0]
    assert read == Counter(paths[1:4])


def test_the_largest_number_that_the_reader_lets_through(tmp_path: Path) -> None:
    play = Play()
    play.open(0)
    play.post(10, 1, MAX_NUMBER, BAG, [MAX_NUMBER])
    hourly(tmp_path, [(MAX_NUMBER, BAG, 1, MAX_NUMBER, "")])
    assert told(tmp_path, play)[1:] == NONE[1:]


def test_nothing_was_posted(tmp_path: Path) -> None:
    hourly(tmp_path, [THE_BAG])
    assert told(tmp_path, Play()) == told(tmp_path) == NONE
