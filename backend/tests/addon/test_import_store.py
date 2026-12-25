"""P18: the tables of the import (spec 13 sections 1, 2, 4 and 9), against a real database."""

from __future__ import annotations

import gc
import json
import time
import tracemalloc
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from psycopg.types.json import Jsonb

from fah.addon import store
from fah.addon.chunks import MAX_NUMBER, Part, Record, UploadError, read_parts
from fah.addon.model import (
    DAY,
    Catalogue,
    Decision,
    LedgerChange,
    NewRow,
    Row,
    Source,
    Stored,
    Tie,
    Why,
)
from fah.addon.store import Booking, Gap, Saved, Uploaded
from fah.db import users
from fah.db.migrate import migrate
from fah.ledger import core
from fah.ledger import store as ledger
from tests import conftest
from tests.addon import example
from tests.addon.records import (
    AGILITY,
    ALDA,
    BAG,
    BERT,
    BOLT,
    CLOTH,
    HEALING,
    HOUR,
    LEATHER,
    NOW,
    ORK,
    POTION,
    SCALE,
    STEW,
    SWORD,
    T0,
    THREAD,
    TUNIC,
    Play,
    World,
    link,
    parts,
    saved,
    trade,
)

pytestmark = pytest.mark.db

ME, BOB = 1, 2


@pytest.fixture(scope="module")
def tables() -> Iterator[psycopg.Connection]:
    with psycopg.connect(conftest.require_db_url(), autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        migrate(conn)
        assert users.create_user(conn, "bob", "").user_id == BOB
        yield conn


@pytest.fixture
def db(tables: psycopg.Connection) -> Iterator[psycopg.Connection]:
    """What a test writes is gone after it, and ids begin at 1, as those of `World`."""
    with tables.transaction(force_rollback=True):
        for ids in ("trade_trade_id_seq", "trade_batch_seq"):
            tables.execute("SELECT setval(%s, 1, false)", (ids,))
        yield tables


def upload(db: psycopg.Connection, *plays: Play, uid: int = ME, now: int = NOW) -> Saved:
    with db.transaction():
        return store.save(db, uid, parts(*plays, now=now), now)


def at(t: int) -> datetime:
    """The time `t` seconds after `T0`."""
    return datetime.fromtimestamp(T0 + t, UTC)


def table(db: psycopg.Connection, uid: int = ME) -> dict[str, tuple[Any, ...]]:
    """What `addon_record` holds: guid, time after `T0`, kind, payload and decision by id."""
    rows = db.execute(
        "SELECT record_id, guid, extract(epoch FROM ts)::bigint - %s, kind, payload, decision"
        " FROM addon_record WHERE user_id = %s ORDER BY record_id",
        (T0, uid),
    )
    return {row[0]: row[1:] for row in rows}


def characters(db: psycopg.Connection) -> list[tuple[Any, ...]]:
    return db.execute(
        "SELECT guid, user_id, name, faction, house_id, include FROM addon_character ORDER BY guid"
    ).fetchall()


def loaded(db: psycopg.Connection, uid: int = ME, now: int = NOW) -> Source:
    with db.transaction():
        return store.load(db, uid, now)


def count(play: Play) -> int:
    """The records of a session, where every line of a visit is one."""
    return sum(len(r.get("rows", " ")) for r in play.records)


def clicks(s: int, n: int, **fields: Any) -> Play:
    """A session with `n` records."""
    play = Play(s, **fields)
    for i in range(n):
        play.close(s + i + 1)
    return play


# --- an upload (1) -----------------------------------------------------------------------


def test_an_upload_is_stored_record_by_record(db: psycopg.Connection) -> None:
    play = Play()
    first = play.add(5, "open", npc=8670, maps=[1453, 1415], gold=10)
    won = play.won(70, 60, 10, 9_500)
    got = upload(db, play)
    letter = {
        "type": "buyer",
        "what": "won",
        "name": "Cloth",
        "gold": 0,
        "seen": T0 + 70,
        "left": 29.99988,
        "att": [[CLOTH, link(CLOTH), 10, "Cloth"]],
        "count": 10,
        "bid": 9_500,
    }
    assert table(db) == {
        f"AAAA0001-{T0}-0": (ALDA, 0, "session", play.header, None),
        first: (ALDA, 5, "open", {"npc": 8670, "maps": [1453, 1415], "gold": 10}, None),
        won: (ALDA, 70, "letter", letter, None),
    }
    assert got == Saved(
        parts=1,
        damaged=0,
        new=2,
        known=0,
        changed=0,
        too_old=0,
        skipped={},
        left_over=0,
        versions=["1.0"],
        characters=[Uploaded("Testalda Beispiel", "Alliance", "accepted")],
    )


def test_every_line_of_a_visit_is_a_record_with_the_fields_of_the_visit(
    db: psycopg.Connection,
) -> None:
    play = Play()
    play.close(5)
    visit = play.shop(100, (SCALE, -10, 25, 0, 0), (POTION, -2, 30, 0, 0))
    assert upload(db, play).new == 3
    fields = {"from": T0 + 40, "after": 1, "npc": 1, "rise": 310, "fall": 0}
    stored = table(db)
    assert stored[f"{visit}-1"] == (
        *(ALDA, 100, "shop"),
        fields | {"row": [SCALE, link(SCALE), -10, 25, 0, 0]},
        None,
    )
    assert stored[f"{visit}-2"][3] == fields | {"row": [POTION, link(POTION), -2, 30, 0, 0]}
    assert visit not in stored


def test_the_answer_counts_damaged_parts_and_records_that_the_reader_left_out(
    db: psycopg.Connection,
) -> None:
    one, two = parts(clicks(0, 3), clicks(DAY, 2, db="BBBB0001"))
    one.skipped["damaged"], one.skipped["unknown kind"], two.skipped["damaged"] = 1, 2, 3
    got = store.save(db, ME, [one, None, two, None], NOW)
    assert (got.parts, got.damaged, got.new) == (4, 2, 5)
    assert got.skipped == {"damaged": 4, "unknown kind": 2}


def test_the_newest_version_of_the_addon_comes_first(db: psycopg.Connection) -> None:
    """The newest is the one of the newest session: its name does not tell."""
    first, old, middle, new = parts(*[clicks(d * DAY, 1, db=f"AAAA000{d}") for d in range(4)])
    first.version, old.version, middle.version, new.version = "1.9", "1.10", "", "1.9"
    assert store.save(db, ME, [new, middle, old, first], NOW).versions == ["1.9", "1.10"]
    assert store.save(db, ME, [first, old, middle, new], NOW).versions == ["1.9", "1.10"]


def test_a_part_is_stored_before_the_next_one_is_unpacked(db: psycopg.Connection) -> None:
    """The process has 400 MB for all users: nothing of a part may be left."""

    def alive() -> int:
        return sum(isinstance(o, Part | Record | Stored) for o in gc.get_objects())

    before = alive()

    def one_by_one() -> Iterator[Part | None]:
        for day in range(3):
            assert alive() == before
            yield from read_parts(saved(clicks(day * DAY, 2)), NOW)

    assert store.save(db, ME, one_by_one(), NOW).new == 6


def test_the_parts_of_a_file_may_come_in_any_order(db: psycopg.Connection) -> None:
    """A session is in two of them here, each time with its header."""
    one, _ = example.first_evening()
    two = example.second_evening(one)
    [part] = parts(one, two)
    half = len(part.records) // 2
    first = replace(part, records=part.records[:half], states={})
    second = replace(part, records=part.records[half:])
    outcomes = []
    for order in ([first, second], [second, first]):
        with db.transaction(force_rollback=True):
            got = store.save(db, ME, order, NOW)
            assert got.new == count(one) + count(two)
            outcomes.append((got, table(db), characters(db), state(db)))
    assert outcomes[0] == outcomes[1]


def test_nothing_is_stored_of_a_file_that_fails_in_its_middle(db: psycopg.Connection) -> None:
    def broken() -> Iterator[Part | None]:
        yield from parts(clicks(0, 3))
        raise UploadError("this file holds more notes than the addon keeps")

    with pytest.raises(UploadError), db.transaction():
        store.save(db, ME, broken(), NOW)
    assert (table(db), characters(db)) == ({}, [])
    assert upload(db, clicks(0, 3)).new == 3  # and nothing is in the way of the next one


def test_the_same_file_twice(db: psycopg.Connection) -> None:
    one, _ = example.first_evening()
    two = example.second_evening(one)
    n = count(one) + count(two)
    first = upload(db, one, two)
    assert (first.new, first.known, first.changed) == (n, 0, 0)
    before = table(db)
    again = upload(db, one, two)
    assert (again.new, again.known, again.changed) == (0, n, 0)
    assert table(db) == before


def test_a_record_that_comes_again_with_other_content_stays_as_it_was(
    db: psycopg.Connection,
) -> None:
    first = Play()
    kept = first.sold(20, 10, 1, 100)
    same = first.close(30)
    upload(db, first)
    other = Play(build="71999")  # headers are not compared
    other.sold(20, 10, 1, 200)
    other.close(30)
    new = other.close(40)
    got = upload(db, other)
    assert (got.new, got.known, got.changed) == (1, 2, 1)
    stored = table(db)
    assert stored[kept][3]["bid"] == 100
    assert stored[f"AAAA0001-{T0}-0"][3]["build"] == "71619"
    assert same in stored
    assert new in stored


def test_a_record_that_stands_twice_in_one_file_counts_once(db: psycopg.Connection) -> None:
    [first], [second], [third] = parts(clicks(0, 2)), parts(clicks(0, 3)), parts(clicks(0, 1))
    third.records[0] = replace(third.records[0], kind="end", data={"gold": 1})
    got = store.save(db, ME, [first, second, third], NOW)
    assert (got.new, got.known, got.changed) == (3, 3, 1)
    assert [r[2] for r in table(db).values()] == ["session", "close", "close", "close"]


def test_one_record_many_times_over_does_not_hold_up_the_import(db: psycopg.Connection) -> None:
    """Such a file is tiny. With each one compared to all the others it took over a minute, and
    everybody waits for the end of an upload."""
    [part] = parts(clicks(0, 1))
    part.records *= 1_000
    db.execute("SET LOCAL statement_timeout = '5s'")
    got = store.save(db, ME, [part] * 30, NOW)
    assert (got.new, got.known, got.changed) == (1, 29_999, 0)


def test_sessions_that_began_more_than_80_days_ago_are_left_out(db: psycopg.Connection) -> None:
    """As a whole, also what was recorded after midnight."""
    evening = Play()
    evening.shop(100, (SCALE, -10, 25, 0, 0), (POTION, -2, 30, 0, 0))
    evening.close(6 * HOUR)
    last = clicks(DAY, 1)
    got = upload(db, evening, last, now=T0 + 80 * DAY + 1)
    assert (got.new, got.too_old) == (1, 3)
    assert list(table(db)) == [f"AAAA0001-{T0 + DAY}-0", f"AAAA0001-{T0 + DAY}-1"]
    assert upload(db, evening, last, now=T0 + 80 * DAY).new == 3


# --- states ------------------------------------------------------------------------------


def state(db: psycopg.Connection, guid: str = ALDA) -> tuple[dict[str, Any], int]:
    """What a character holds, and the time of it after `T0`."""
    row = db.execute(
        "SELECT state, extract(epoch FROM state_ts)::bigint - %s FROM addon_character"
        " WHERE guid = %s",
        (T0, guid),
    ).fetchone()
    assert row is not None
    return row[0], row[1]


def gold(t: int, copper: int) -> dict[str, dict[str, int]]:
    return {"gold": {"t": T0 + t, "gold": copper}}


def test_each_part_of_a_state_is_replaced_by_a_newer_look_only(db: psycopg.Connection) -> None:
    here = clicks(0, 1)
    here.look(100, gold=1_000)
    here.look(200, bags=[(CLOTH, 5)])
    here.look(300, bank=[(CLOTH, 9)])
    upload(db, here)
    goods = {part: here.state[part] for part in ("bags", "bank")}
    assert state(db) == (gold(100, 1_000) | goods, 300)
    other = clicks(0, 1, db="BBBB0001")
    other.look(250, gold=2_000, mail=[(BAG, 1)], purse=40)
    other.look(200, bags=[(CLOTH, 77)])  # not newer
    other.look(299, bank=[])  # older
    upload(db, other)
    mail = {"mail": {"t": T0 + 250, "rows": [[BAG, link(BAG), 1]], "gold": 40, "more": 0}}
    assert state(db) == (gold(250, 2_000) | goods | mail, 300)  # the newest of these times
    other.look(400, gold=3_000)
    upload(db, other)
    assert state(db) == (gold(400, 3_000) | goods | mail, 400)


def test_a_state_may_come_before_the_header_of_its_character(db: psycopg.Connection) -> None:
    """The addon writes the states into one part, and a table of Lua has no order."""
    [part] = parts(clicks(0, 1))
    first = replace(part, sessions={}, records=[], states={ALDA: gold(100, 1_000)})
    rest = replace(part, states={ALDA: gold(50, 7)})
    store.save(db, ME, [first, rest], NOW)
    assert state(db) == (gold(100, 1_000), 100)


def test_the_state_of_a_character_that_is_not_ours_is_not_stored(db: psycopg.Connection) -> None:
    theirs, ours = clicks(0, 1, guid=BERT), clicks(60, 1)
    theirs.look(100, gold=1)
    upload(db, theirs, uid=BOB)
    theirs.look(200, gold=2)
    ours.look(200, gold=2)
    upload(db, theirs, ours)
    assert state(db, BERT) == (gold(100, 1), 100)
    assert state(db) == (gold(200, 2), 200)


# --- whose, where, what (2) --------------------------------------------------------------


@pytest.mark.parametrize(
    ("header", "result"), [({"region": "US"}, "region"), ({"hc": 1}, "ruleset")]
)
def test_of_a_refused_character_only_the_headers_are_stored_without_its_name(
    db: psycopg.Connection, header: dict[str, Any], result: Any
) -> None:
    play = Play(**header)
    play.won(20, 10, 1, 100)
    play.look(30, gold=5)
    got = upload(db, play)
    assert got.characters == [Uploaded("Testalda Beispiel", "Alliance", result)]
    assert (got.new, got.known) == (0, 0)
    told = {name: value for name, value in play.header.items() if name != "name"}
    assert table(db) == {f"AAAA0001-{T0}-0": (ALDA, 0, "session", told, None)}
    assert characters(db) == []


def test_a_character_belongs_to_the_first_user_who_uploads_it(db: psycopg.Connection) -> None:
    mine = clicks(0, 2)
    upload(db, mine)
    before = table(db)
    theirs = clicks(DAY, 3, guid=BERT)
    got = upload(db, mine, theirs, uid=BOB)
    assert got.characters == [
        Uploaded("Testalda Beispiel", "Alliance", "other_user"),
        Uploaded("Testbert Beispiel", "Alliance", "accepted"),
    ]
    assert got.new == 3
    stored = table(db, BOB)
    assert [(row[0], row[2]) for row in stored.values()] == [
        (ALDA, "session"),
        (BERT, "session"),
        *[(BERT, "close")] * 3,
    ]
    assert "name" not in stored[f"AAAA0001-{T0}-0"][3]
    assert table(db) == before
    assert [row[:2] for row in characters(db)] == [(ALDA, ME), (BERT, BOB)]


def test_two_users_who_upload_the_same_new_characters_at_the_same_moment(
    tables: psycopg.Connection,
) -> None:
    """The second one waits for the first at the first character that both have, whatever the order
    in their files: they never wait for each other."""
    theirs = clicks(0, 1, guid=BERT), clicks(HOUR, 1, guid=ALDA)
    waits = "SELECT cardinality(pg_blocking_pids(%s))"
    try:
        with (
            psycopg.connect(conftest.require_db_url(), autocommit=True) as other,
            ThreadPoolExecutor() as pool,
        ):
            with tables.transaction():
                upload(tables, clicks(0, 1, guid=ALDA))
                late = pool.submit(upload, other, *theirs, uid=BOB)
                while tables.execute(waits, (other.info.backend_pid,)).fetchone() == (0,):
                    assert not late.done()
                    time.sleep(0.01)
                upload(tables, clicks(HOUR, 1, guid=BERT))
            assert [c.result for c in late.result().characters] == ["other_user", "other_user"]
        assert [row[:2] for row in characters(tables)] == [(ALDA, ME), (BERT, ME)]
        assert {row[2] for row in table(tables, BOB).values()} == {"session"}
    finally:
        for uid in (ME, BOB):
            store.delete_data(tables, uid)


def test_the_home_house_comes_from_the_faction(db: psycopg.Connection) -> None:
    upload(db, clicks(0, 1), clicks(HOUR, 1, guid=ORK))
    assert characters(db) == [
        (ALDA, ME, "Testalda Beispiel", "Alliance", 111, True),
        (ORK, ME, "Testork Beispiel", "Horde", 114, True),
    ]


def test_the_best_session_of_an_upload_decides(db: psycopg.Connection) -> None:
    """A client that could not tell its flags yet costs no evening."""
    unread: dict[str, Any] = {"pvp": None, "rp": None, "hc": None, "mode": None}
    got = upload(
        db,
        clicks(0, 1, **unread),
        clicks(HOUR, 1),
        clicks(2 * HOUR, 1, guid=BERT, **unread),
        clicks(3 * HOUR, 1, guid=BERT, region="US"),
    )
    assert [c.result for c in got.characters] == ["accepted", "off"]
    assert [row[-1] for row in characters(db)] == [True, False]
    assert got.new == 4


def test_a_later_upload_does_not_switch_a_character(db: psycopg.Connection) -> None:
    unread: dict[str, Any] = {"region": None}
    upload(db, clicks(0, 1), clicks(HOUR, 1, guid=BERT, **unread))
    got = upload(db, clicks(DAY, 1, **unread), clicks(DAY + HOUR, 1, guid=BERT))
    assert [c.result for c in got.characters] == ["accepted", "off"]
    assert [row[-1] for row in characters(db)] == [True, False]
    assert got.new == 2


def test_the_user_switches_a_character(db: psycopg.Connection) -> None:
    play = clicks(0, 2, guid=BERT, region=None)
    upload(db, play)
    assert loaded(db).records == {}
    assert store.set_include(db, ME, BERT, True)
    source = loaded(db)
    assert source.characters[BERT].include
    assert len(source.records[BERT]) == 2
    assert [c.result for c in upload(db, play).characters] == ["accepted"]
    assert store.set_include(db, ME, BERT, False)
    assert [c.result for c in upload(db, play).characters] == ["off"]
    assert not store.set_include(db, BOB, BERT, True)  # not his
    assert not store.set_include(db, ME, ALDA, True)  # nobody's
    assert [row[-1] for row in characters(db)] == [False]


@pytest.mark.parametrize("missing", ["name", "faction"])
def test_a_character_waits_until_a_session_tells_who_it_is(
    db: psycopg.Connection, missing: str
) -> None:
    nameless = clicks(0, 2)
    del nameless.header[missing]
    got = upload(db, nameless)
    assert [(c.result, got.new) for c in got.characters] == [("off", 2)]
    assert characters(db) == []
    assert loaded(db).records == {}
    assert [c.result for c in upload(db, clicks(DAY, 1)).characters] == ["accepted"]
    assert len(loaded(db).records[ALDA]) == 3


def test_a_character_has_the_name_of_its_newest_session(db: psycopg.Connection) -> None:
    def named(s: int, name: str | None) -> Play:
        return clicks(s, 1, name=name)

    def name() -> Any:
        return characters(db)[0][2]

    upload(db, named(DAY, "Testalda"))
    upload(db, named(0, "Fremder Spieler"))  # an older file, uploaded later
    assert name() == "Testalda"
    # the file lists its sessions in any order, and the last one could not tell
    got = upload(
        db,
        named(4 * DAY, None),
        named(3 * DAY, "Testalda Beispiel"),
        named(2 * DAY, "Fremder Spieler"),
    )
    assert [c.name for c in got.characters] == ["Testalda Beispiel"]
    assert name() == "Testalda Beispiel"


def test_the_characters_come_by_name(db: psycopg.Connection) -> None:
    """In this order the page shows the gold of each."""
    upload(db, clicks(0, 1), clicks(DAY, 1, guid=BERT, name="Fremder Spieler"))
    assert list(loaded(db).characters) == [BERT, ALDA]


def test_a_name_is_not_given_to_the_character_of_another_user(db: psycopg.Connection) -> None:
    upload(db, clicks(DAY, 1, name="Fremder Spieler", faction=None))  # nobody's yet
    upload(db, clicks(0, 1), uid=BOB)
    upload(db, clicks(DAY, 1, name="Fremder Spieler"))
    assert characters(db) == [(ALDA, BOB, "Testalda Beispiel", "Alliance", 111, True)]


def test_nothing_is_read_of_a_character_that_turns_out_to_be_another_users(
    db: psycopg.Connection,
) -> None:
    upload(db, clicks(DAY, 2, name=None))  # kept, because nobody knew yet who it is
    upload(db, clicks(0, 1), uid=BOB)
    assert len(table(db)) == 3
    assert loaded(db).records == {}


# --- limits (1, "Memory") ----------------------------------------------------------------


def test_the_limits_are_those_of_the_spec() -> None:
    assert (store.MAX_NEW, store.MAX_CONTENT) == (30_000, 60_000)
    assert (store.MAX_SESSIONS, store.MAX_RECORDS) == (20_000, 1_000_000)
    assert (store.UPLOAD_DAYS, store.KEEP_DAYS) == (80, 90)


def test_the_oldest_sessions_lose_their_content(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store, "MAX_CONTENT", 7)
    # sessions of the same number as the first one here, and newer ones
    upload(db, clicks(0, 3, guid=BERT), clicks(5 * DAY, 4, guid=BERT), uid=BOB)
    evenings = [clicks(d * DAY, 3) for d in range(3)]
    upload(db, *evenings[1:])
    assert loaded(db).since == NOW - 80 * DAY
    db.execute("UPDATE addon_record SET decision = 'left' WHERE kind <> 'session'")
    upload(db, evenings[0], clicks(3 * DAY, 1))  # ten records: the oldest three go
    full = {record: row[3] is not None for record, row in table(db).items()}
    gone = [f"AAAA0001-{T0}-{n}" for n in (1, 2, 3)]
    assert [record for record, there in full.items() if not there] == gone
    source = loaded(db)
    assert source.since == T0 + 3 + 1  # a second after the newest that is gone
    assert not {r.id for r in source.records[ALDA]} & set(gone)
    assert len(source.records[ALDA]) == 7
    assert (len(source.sessions), len(source.decisions)) == (4, 6)
    # another evening: the next one goes as a whole, although one record would have been enough
    upload(db, clicks(4 * DAY, 1))
    assert len(loaded(db).records[ALDA]) == 5
    # what came before is known, and stays without its content
    again = upload(db, *evenings)
    assert (again.new, again.known, again.changed) == (0, 9, 0)
    assert len(loaded(db).records[ALDA]) == 5
    # and takes no room from what another computer brings of the time before
    upload(db, clicks(HOUR, 2, db="BBBB0001"), clicks(-DAY, 1, db="BBBB0001"))
    left = [(r.db, r.session - T0) for r in loaded(db).records[ALDA]]
    assert left[:2] == [("BBBB0001", HOUR)] * 2 and len(left) == 7
    assert len(loaded(db, BOB).records[BERT]) == 7


def test_the_oldest_sessions_lose_long_content_too(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """60,000 letters with 16 goods each were 7 MB of file and 600 MB of memory. Such a letter has
    1,000 characters of text, a usual record 90."""
    assert store.MAX_CONTENT_SIZE == 10_000_000
    evenings = [Play(d * DAY) for d in range(3)]
    theirs = Play(2 * DAY, guid=BERT)
    for play in (*evenings, theirs):
        play.sold(play.number - T0 + 20, 10, 1, 100, name="x" * 300)
    upload(db, theirs, uid=BOB)
    (size,) = db.execute("SELECT max(length(payload::text)) FROM addon_record").fetchone() or (0,)
    monkeypatch.setattr(store, "MAX_CONTENT_SIZE", 2 * size)
    upload(db, *evenings[:2])
    assert len(loaded(db).records[ALDA]) == 2
    upload(db, evenings[2])
    source = loaded(db)
    assert [r.session for r in source.records[ALDA]] == [T0 + DAY, T0 + 2 * DAY]
    assert source.since == T0 + 20 + 1


def test_the_states_of_a_user_have_a_limit(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The next file may always bring other characters."""
    guids = ALDA, BERT, ORK, "Player-1-0000000D"
    files = [clicks(0, 1, guid=guid) for guid in guids]
    for play in files:
        play.look(100, bags=[(CLOTH, 5)])
    upload(db, files[0])
    size = len(json.dumps(files[0].state))
    monkeypatch.setattr(store, "MAX_STATE_SIZE", 2 * size)
    upload(db, files[1], uid=BOB)
    upload(db, files[2])
    with pytest.raises(UploadError, match="the server holds too many notes of yours"):
        upload(db, files[3])


def test_a_header_is_no_record_of_the_limits(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    for limit in ("MAX_CONTENT", "MAX_NEW", "MAX_RECORDS"):
        monkeypatch.setattr(store, limit, 4)
    got = upload(db, clicks(0, 2), clicks(DAY, 2))
    assert (got.new, got.left_over) == (4, 0)
    assert all(row[3] is not None for row in table(db).values())


def test_sessions_of_one_second_lose_their_content_one_by_one(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two computers: the session is the file's id and the number."""
    monkeypatch.setattr(store, "MAX_CONTENT", 3)
    upload(db, clicks(0, 2), clicks(0, 2, guid=BERT, db="BBBB0001"))
    assert set(loaded(db).records) == {BERT}


def test_an_upload_brings_at_most_30_000_new_records_the_oldest_ones(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store, "MAX_NEW", 4)
    evening = Play()
    evening.close(5)
    evening.shop(100, (SCALE, -10, 25, 0, 0), (POTION, -2, 30, 0, 0), (BAG, -1, 5, 0, 0))
    evening.close(200)
    files = [evening, clicks(DAY, 2), clicks(2 * DAY, 1)]
    files[2].look(2 * DAY + 60, gold=100)
    first = upload(db, *reversed(files))
    assert (first.new, first.known, first.left_over) == (4, 0, 4)
    assert list(table(db)) == [f"AAAA0001-{T0}-{rest}" for rest in ("0", "1", "2-1", "2-2", "2-3")]
    assert store.gaps(db, ME, NOW) == []  # they are not missing
    assert loaded(db).behind  # stock and gold wait for the rest
    # The next one brings the rest, a session with its header. What is known does not count.
    second = upload(db, *files)
    assert (second.new, second.known, second.left_over) == (4, 4, 0)
    assert len(table(db)) == 8 + 3
    assert not loaded(db).behind


def test_too_many_sessions(db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store, "MAX_SESSIONS", 2)
    upload(db, clicks(0, 1), uid=BOB)
    upload(db, clicks(0, 1, guid=BERT), Play(DAY, guid=BERT, region="US"))
    before = table(db)
    with pytest.raises(UploadError, match=r'; delete the addon.s data under "Characters", then'):
        upload(db, clicks(2 * DAY, 1, guid=BERT))
    assert table(db) == before  # nothing of it is stored


def test_too_many_records(db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    upload(db, clicks(0, 9), uid=BOB)
    monkeypatch.setattr(store, "MAX_RECORDS", 4)
    monkeypatch.setattr(store, "MAX_CONTENT", 2)
    upload(db, clicks(0, 2, guid=BERT), clicks(DAY, 2, guid=BERT))
    with pytest.raises(UploadError, match="the server holds too many notes of yours"):
        upload(db, clicks(2 * DAY, 1, guid=BERT))  # those without content count


# --- what the rules need -----------------------------------------------------------------


class Both:
    """The same uploads and bookings in the database and in `World`, compared after each one:
    the rules are tested with `World` alone."""

    def __init__(self, db: psycopg.Connection, trades: Sequence[core.Trade] = ()) -> None:
        self.db, self.world = db, World(trades=trades)
        ledger.change(db, ME, add=[ledger.NewTrade(t) for t in trades])
        self.compare()

    def upload(self, *plays: Play) -> None:
        upload(self.db, *plays)
        self.world.add(*plays)
        self.compare()

    def apply(self, change: LedgerChange, number: int | None = None) -> int | None:
        source = loaded(self.db)
        got = store.apply(self.db, ME, source, change, number=number)
        want = self.world.apply(change, number)
        assert got in (want, None)
        self.compare()
        return got

    def compare(self) -> None:
        got, want = loaded(self.db), self.world.source()
        assert (got.now, got.since, got.wallet_ts) == (want.now, want.since, want.wallet_ts)
        assert got.characters == want.characters
        assert got.sessions == want.sessions
        # no rule of the import reads `gold`, and there are many
        read = {who: [r for r in rs if r.kind != "gold"] for who, rs in want.records.items()}
        assert got.records == read
        assert got.decisions == want.decisions
        assert got.links == sorted(want.links, key=lambda k: (k.trade_id, k.record_id))
        assert list(got.trades.values()) == sorted(
            want.trades.values(), key=lambda t: (t.ts, t.trade_id)
        )
        assert got.home_house == want.home_house


def new(row: Row, *ties: Tie | str, key: str = "", why: Why = "") -> NewRow:
    return NewRow(row, key, why, tuple(Tie(t) if isinstance(t, str) else t for t in ties))


def before(t: core.Trade) -> dict[str, Any]:
    return {
        "ts": t.ts.isoformat(),
        "qty": t.qty,
        "unit_price": t.unit_price,
        "total": t.total,
        "cut": t.cut,
    }


def ids(play: Play, kind: str) -> list[str]:
    """The records of one kind in a session."""
    return [f"{play.db}-{play.number}-{r['n']}" for r in play.records if r["k"] == kind]


def test_load_gives_what_the_rules_were_tested_with(db: psycopg.Connection) -> None:
    """Two evenings of two characters on two computers, two bookings, an undo, and the data
    deleted and uploaded again."""
    by_hand = trade(1, 100, "buy", 10, 10_000)
    scales = trade(2, 200, "buy", 6, 3_100, sku=SCALE, note="from the guild", source="csv")
    both = Both(db, [by_hand, scales])
    one, _ = example.first_evening()
    both.upload(one)
    two = example.second_evening(one)
    two.add(example.at(21, 15), "gold", gold=5)
    other = Play(3 * HOUR, guid=ORK, db="BBBB0001")
    lost = [other.back(3 * HOUR + 60 + i, 3 * HOUR, 1, BAG) for i in range(2)]
    other.look(4 * HOUR, bags=[(BAG, 2)])
    both.upload(two, other)
    bought, casts, letters = (ids(two, kind) for kind in ("buy_ok", "cast", "letter"))

    guess = Row(T0 + 1_900, 111, SWORD, "adjust", 1, 0, source="addon-fill", note="unknown cost")
    decided: dict[str, Decision | None] = dict.fromkeys([*bought[:2], *casts[:2], *lost], "booked")
    first = LedgerChange(
        rows=[
            new(Row(T0 + 12, 111, BOLT, "buy", 10, 9_590), bought[0], letters[0]),
            new(guess, letters[1], why="unknown"),
            new(Row(T0 + 2_000, 111, CLOTH, "craft_in", 6, 6_000, craft="a"), casts[0]),
            new(Row(T0 + 2_000, 111, BAG, "craft_out", 1, 6_000, craft="a"), casts[0]),
            new(Row(T0 + 2_100, 111, CLOTH, "craft_in", 4, 4_000, craft="b"), casts[1]),
            new(Row(T0 + 2_100, 111, BAG, "craft_out", 1, 4_000, craft="b"), casts[1]),
            new(Row(T0 + 9_000, 114, BAG, "deposit_lost", 1, 300), *lost),
        ],
        ties=[(2, Tie(bought[1], before={}))],
        decisions=decided | {letters[2]: "left"},
        wallet=(1_550_000, T0 + 11_640),
    )
    assert both.apply(first) == 1

    # The next booking corrects a trade of the first one, makes its guess again, takes a trade
    # logged by hand in place of a purchase, and opens what was left out.
    purchase = both.world.trades[3]
    guessed_again = new(guess, Tie(letters[1], 1, at(NOW - T0)), why="unknown")
    second = LedgerChange(
        rows=[guessed_again],
        update={
            3: replace(purchase, qty=9, total=8_631),
            1: replace(by_hand, ts=at(280), total=9_650, unit_price=965),
        },
        delete={4},
        ties=[
            (3, Tie(letters[3], before=before(purchase))),
            (1, Tie(bought[2], before=before(by_hand))),
        ],
        untie={(3, letters[0])},
        decisions={letters[2]: None, bought[2]: "booked"},
    )
    assert both.apply(second) == 2

    undo = LedgerChange(
        rows=[guessed_again],
        update={3: purchase, 1: by_hand},
        delete={max(both.world.trades)},
        untie={(3, letters[3]), (1, bought[2])},
        decisions={bought[2]: None},
    )
    assert both.apply(undo, number=2) is None  # nothing carries its number any more

    store.delete_data(db, ME)
    both.world.delete_data()
    both.compare()
    assert loaded(db).decisions == {}
    # What a trade rests on comes back as booked, what was left is asked again.
    both.upload(one, two, other)
    assert set(loaded(db).decisions.values()) == {"booked"}


def test_a_character_that_changes_its_owner_comes_undecided(db: psycopg.Connection) -> None:
    play = clicks(0, 1)
    record = play.won(20, 10, 1, 100)
    upload(db, play)
    row = new(Row(T0 + 20, 111, CLOTH, "buy", 1, 100), record)
    store.apply(db, ME, loaded(db), LedgerChange(rows=[row], decisions={record: "booked"}))
    store.delete_data(db, ME)
    assert [c.result for c in upload(db, play, uid=BOB).characters] == ["accepted"]
    source = loaded(db, BOB)
    assert (len(source.records[ALDA]), source.decisions) == (2, {})


def test_nothing_of_another_user_is_loaded(db: psycopg.Connection) -> None:
    ledger.change(db, BOB, add=[ledger.NewTrade(trade(0, 0, "buy", 1, 100))])
    theirs = clicks(0, 2, guid=BERT)
    upload(db, theirs, uid=BOB)
    source = loaded(db, BOB)
    [bobs] = source.trades
    row = new(Row(T0, 111, CLOTH, "buy", 1, 5), f"AAAA0001-{T0}-1")
    decided: dict[str, Decision | None] = {f"AAAA0001-{T0}-2": "left"}
    assert store.apply(db, BOB, source, LedgerChange(rows=[row], decisions=decided)) == 1
    ledger.set_wallet(db, BOB, 5, at(0))
    empty = loaded(db)
    assert (empty.characters, empty.sessions, empty.records, empty.decisions) == ({}, {}, {}, {})
    assert (empty.links, empty.trades, empty.wallet_ts) == ([], {}, 0)
    # his booking is not mine, and my changes do not touch his
    assert store.bookings(db, ME, 0) == []
    assert store.booking(db, ME, 1) is None
    mine = LedgerChange(
        untie={(bobs + 1, f"AAAA0001-{T0}-1")}, decisions={f"AAAA0001-{T0}-2": None}
    )
    store.apply(db, ME, empty, mine)
    after = loaded(db, BOB)
    assert (len(after.links), after.decisions) == (1, decided)


@pytest.mark.parametrize(
    ("settings", "home", "asks"),
    [
        ({}, 111, False),
        ({"trade_blackwater": True}, 111, True),
        ({"home_house": 114}, 114, False),
        ({"home_house": 117}, 117, True),
    ],
)
def test_an_unknown_house_is_asked_only_where_the_user_trades_on_blackwater(
    db: psycopg.Connection, settings: dict[str, Any], home: int, asks: bool
) -> None:
    for name, value in settings.items():
        db.execute("INSERT INTO user_setting VALUES (%s, %s, %s)", (ME, name, Jsonb(value)))
    source = loaded(db)
    assert (source.home_house, source.asks_house) == (home, asks)


def test_the_newest_entry_of_the_wallet_counts(db: psycopg.Connection) -> None:
    for t in (100, 300, 200):
        ledger.set_wallet(db, ME, 7, at(t))
    assert loaded(db).wallet_ts == T0 + 300


def test_links_of_records_that_are_gone(db: psycopg.Connection) -> None:
    """They are needed as far back as a trade can be one that the user logged by hand; the others
    would be those of years."""
    now = T0 + 90 * DAY
    since = now - 80 * DAY
    old, edge, late = [
        trade(i, t - T0, "buy", 1, 100)
        for i, t in enumerate((since - 2 * DAY - 1, since - 2 * DAY, since), 1)
    ]
    ledger.change(db, ME, add=[ledger.NewTrade(t) for t in (old, edge, late)])
    play = clicks(20 * DAY, 1)
    upload(db, play, now=now)
    here = f"AAAA0001-{play.number}-1"
    ties = [(i, Tie(f"BBBB0001-{T0}-{i}", before={})) for i in (1, 2, 3)] + [(1, Tie(here))]
    store.apply(db, ME, loaded(db, now=now), LedgerChange(ties=ties))
    assert [(k.trade_id, k.guid, k.kind) for k in loaded(db, now=now).links] == [
        (1, ALDA, "close"),
        (2, None, None),
        (3, None, None),
    ]


def test_what_has_lost_its_content_is_not_loaded(db: psycopg.Connection) -> None:
    """No rule reads its decision. Its link is needed as that of a record that is gone."""
    now = T0 + 30 * DAY
    lost, kept = clicks(10 * DAY, 1), clicks(20 * DAY, 1)
    upload(db, lost, kept, now=now)
    [dropped], [full] = ids(lost, "close"), ids(kept, "close")
    db.execute("UPDATE addon_record SET payload = NULL WHERE record_id = %s", (dropped,))
    trades = [trade(i, t * DAY, "buy", 1, 100) for i, t in enumerate((7, 9), 1)]
    ledger.change(db, ME, add=[ledger.NewTrade(t) for t in trades])
    ties = [(i, Tie(record)) for i in (1, 2) for record in (dropped, full)]
    decided: dict[str, Decision | None] = {dropped: "booked", full: "booked"}
    store.apply(db, ME, loaded(db, now=now), LedgerChange(ties=ties, decisions=decided))
    source = loaded(db, now=now)
    assert source.since == T0 + 10 * DAY + 2
    assert [(k.trade_id, k.record_id) for k in source.links] == [(1, full), (2, dropped), (2, full)]
    assert source.decisions == {full: "booked"}


# --- the catalogue (2, "Item") -----------------------------------------------------------


def item(
    db: psycopg.Connection,
    number: int,
    name: str,
    *skus: tuple[int, str, str | None],
    commodity: bool = False,
    sell: int | None = None,
    **other_names: str,
) -> None:
    """An item with its skus: (sku, bonus_key, suffix name)."""
    db.execute(
        "INSERT INTO item (item_id, name, name_i18n, is_commodity, vendor_sell)"
        " VALUES (%s, %s, %s, %s, %s)",
        (number, name, Jsonb(other_names) if other_names else None, commodity, sell),
    )
    for sku, bonus_key, suffix in skus or [(number, "", None)]:
        db.execute(
            "INSERT INTO sku (sku_id, item_id, bonus_key, suffix_name) VALUES (%s, %s, %s, %s)",
            (sku, number, bonus_key, suffix),
        )


def test_the_catalogue_holds_the_items_that_records_states_and_trades_name(
    db: psycopg.Connection,
) -> None:
    names = {CLOTH: "Cloth", LEATHER: "Leather", SCALE: "Scale", STEW: "Stew", BAG: "Bag"}
    for number, name in names.items():
        item(db, number, name, commodity=number in (CLOTH, STEW))
    item(db, THREAD, "Thread", commodity=True)
    item(db, SWORD, "Sword", sell=5_000)
    item(db, POTION, "Potion", commodity=True)
    item(db, BOLT, "Bolt", commodity=True)  # nothing names it
    item(db, TUNIC, "Tunic", (101, AGILITY, "of Agility"), (102, HEALING, "of Healing"))
    db.execute("INSERT INTO vendor_item (item_id, price) VALUES (%s, 10), (%s, 7)", (THREAD, BOLT))
    ledger.change(db, ME, add=[ledger.NewTrade(trade(0, 0, "buy", 1, 9, sku=POTION))])
    play = Play()
    play.recipe(5, 100, None, None, [(CLOTH, 6)])
    play.add(6, "made", item=BAG, qty=1, back=[[LEATHER, 1]])
    play.back(7, 0, 1, SCALE)
    play.shop(100, (THREAD, 15, 0, 10, 1))
    play.add(101, "post", link=link(TUNIC, AGILITY))  # only the link tells the item
    play.look(102, bags=[(SWORD, 1)])
    play.look(103, mail=[(STEW, 1)])
    upload(db, play)
    known = loaded(db).catalogue
    assert known == Catalogue(
        skus={(i, ""): i for i in (*names, THREAD, SWORD, POTION)}
        | {(TUNIC, AGILITY): 101, (TUNIC, HEALING): 102},
        items={i: i for i in (*names, THREAD, SWORD, POTION)} | {101: TUNIC, 102: TUNIC},
        commodities=frozenset({CLOTH, STEW, THREAD, POTION}),
        names={},
        begins={},
        vendor_prices={THREAD: 10},
        vendor_sell={SWORD: 5_000},
    )


def test_a_number_that_no_item_can_have_breaks_nothing(db: psycopg.Connection) -> None:
    """In a link they can be even longer than the reader lets through elsewhere."""
    item(db, CLOTH, "Cloth")
    play = Play()
    play.add(5, "post", item=MAX_NUMBER)
    play.add(6, "post", link=f"item:{10**30}::::::::29:1485:::::::")
    play.add(7, "post", link="no link at all")
    play.add(8, "post", item=CLOTH)
    upload(db, play)
    assert loaded(db).catalogue.items == {CLOTH: CLOTH}


@pytest.mark.parametrize(
    ("letter", "names", "begins"),
    [
        ("Cloth", {1, 9}, None),  # two items of one name
        ("Tunic of Agility", {101}, None),
        ("Tunic", {103}, None),  # the sku whose suffix has no name
        ("Leinenstoff", {1}, None),  # as the German client calls it
        ("Ткань", {1}, None),
        # nobody is called so: the item with the longest name that the text begins with
        ("Tunic of the Owl", None, {101, 102, 103}),
        ("Tunic Cover of the Owl", None, {104}),  # and not the tunic
        ("Tunika der Eule", None, {101, 102, 103}),
        ("Tunics", None, None),  # up to the end of a word
        ("Owl of the Tunic", None, None),
    ],
)
def test_an_item_that_only_a_sale_letter_names(
    db: psycopg.Connection, letter: str, names: set[int] | None, begins: set[int] | None
) -> None:
    item(db, CLOTH, "Cloth", de_DE="Leinenstoff", ru_RU="Ткань")
    item(db, 9, "Cloth")
    item(
        db,
        TUNIC,
        "Tunic",
        (101, AGILITY, "of Agility"),
        (102, HEALING, "of Healing"),
        (103, "1", None),
        de_DE="Tunika",
    )
    item(db, 104, "Tunic Cover")
    play = Play()
    play.sold(20, 10, 1, 100, name=letter)
    play.back(30, 10, 1, POTION)  # the goods lie inside: no need to know their name
    upload(db, play)
    known = loaded(db).catalogue
    key = letter.lower()
    assert known.names == ({key: names} if names else {})
    assert known.begins == ({key: begins} if begins else {})
    # and what was found can be booked
    assert (names or begins or set()) <= known.items.keys()


def test_names_are_asked_for_in_several_queries(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """60,000 invented names would else be one text of many megabytes."""
    monkeypatch.setattr(store, "NAMES_AT_ONCE", 2)
    for number in range(1, 6):
        item(db, number, f"Item {number}")
    play = Play()
    for number in range(1, 6):
        play.sold(20 + number, 10, 1, 100, name=f"Item {number}")
    play.sold(30, 10, 1, 100, name=" ".join(["Item", "1", *["x"] * 100]))
    upload(db, play)
    known = loaded(db).catalogue
    assert known.names == {f"item {number}": {number} for number in range(1, 6)}
    assert list(known.begins.values()) == [{1}]


def test_the_names_get_a_plan_of_their_own_each_time(db: psycopg.Connection) -> None:
    """psycopg prepares what it sends often, and after a few more times Postgres plans it for any
    values: it would then compare every name with every text."""
    play = Play()
    play.sold(20, 10, 1, 100)
    upload(db, play)
    for _ in range(10):
        loaded(db)
    prepared = [q for (q,) in db.execute("SELECT statement FROM pg_prepared_statements")]
    assert any("FROM addon_character" in q for q in prepared)
    assert not [q for q in prepared if "jsonb_each_text" in q]


def rows_read(conn: psycopg.Connection) -> int:
    """Of the records, by this transaction so far."""
    row = conn.execute(
        "SELECT seq_tup_read + idx_tup_fetch FROM pg_stat_xact_user_tables"
        " WHERE relname = 'addon_record'"
    ).fetchone()
    assert row is not None
    return int(row[0])


def closes(conn: psycopg.Connection, uid: int, guid: str, n: int, *, later: int = 0) -> None:
    """Many records at once, without content."""
    conn.execute(
        "INSERT INTO addon_record (user_id, record_id, guid, ts, kind)"
        " SELECT %s, 'BBBB0001-1-' || n, %s, to_timestamp(%s + n), 'close'"
        " FROM generate_series(1, %s) n",
        (uid, guid, NOW + later, n),
    )
    conn.execute("ANALYZE addon_record")


def test_the_rules_read_the_records_of_one_user_alone(db: psycopg.Connection) -> None:
    """Asked for the newest record without content, Postgres likes to go back through those of all
    users, up to a million, until it meets one. Most users have none."""
    upload(db, clicks(0, 99))
    closes(db, BOB, BERT, 5_000)
    before = rows_read(db)
    assert len(loaded(db).records[ALDA]) == 99
    assert rows_read(db) - before < 1_000


def test_the_newest_record_is_found_without_a_look_at_those_of_others(
    db: psycopg.Connection,
) -> None:
    """Every page asks for it, also for a user who has not played for weeks."""
    upload(db, clicks(0, 1))
    closes(db, ME, ALDA, 1_000)
    closes(db, BOB, BERT, 20_000, later=DAY)
    before = rows_read(db)
    assert store.newest(db, ME) == at(NOW - T0 + 1_000)
    assert rows_read(db) - before < 10


def test_long_invented_names_do_not_fill_the_memory(db: psycopg.Connection) -> None:
    names = [f"{n} " + "x " * 140 for n in range(2_000)]
    tracemalloc.start()
    try:
        store._names(db, names)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 30_000_000  # all beginnings of them would take 200


# --- a booking (4) -----------------------------------------------------------------------


def test_the_crafts_of_a_booking_get_batches_of_their_own(db: psycopg.Connection) -> None:
    ledger.change(db, ME, add=[ledger.NewTrade(trade(0, 0, "buy", 9, 900))])
    rows = [
        new(Row(T0 + 9, 111, CLOTH, "craft_in", 1, 100, craft="a")),
        new(Row(T0 + 9, 111, BAG, "craft_out", 1, 100, craft="a")),
        new(Row(T0 + 9, 111, CLOTH, "craft_in", 1, 100, craft="b")),
        new(Row(T0 + 9, 111, BAG, "sell", 1, 300)),
    ]
    store.apply(db, ME, loaded(db), LedgerChange(rows=rows))
    found = db.execute("SELECT side, batch FROM trade ORDER BY trade_id").fetchall()
    first = found[1][1]
    assert found == [
        ("buy", None),
        ("craft_in", first),
        ("craft_out", first),
        ("craft_in", first + 1),
        ("sell", None),
    ]


def test_a_row_that_follows_a_plan_keeps_its_prediction(db: psycopg.Connection) -> None:
    def advice(profit: int) -> dict[str, Any]:
        return {
            "opp_id": 7,
            "strategy": "dip",
            "profile": "balanced",
            "snapshot_ts": at(0),
            "qty": 10,
            "buy_cost": 9_500,
            "sell_price": 1_500,
            "exp_profit": profit,
            "cons_profit": 3_000,
            "days_to_sell": 1.5,
        }

    rows = [
        new(Row(T0 + 9, 111, CLOTH, "buy", 1, 100, opp_id=7, strategy="dip")),
        new(Row(T0 + 9, 111, CLOTH, "buy", 1, 100, opp_id=8, strategy="flip")),  # gone since
        new(Row(T0 + 9, 111, CLOTH, "buy", 1, 100)),
    ]
    store.apply(
        db, ME, loaded(db), LedgerChange(rows=rows), advice={7: advice(4_000), 9: advice(1)}
    )
    assert db.execute("SELECT trade_id, opp_id, exp_profit FROM trade_advice").fetchall() == [
        (1, 7, 4_000)
    ]
    assert db.execute("SELECT opp_id, strategy FROM trade ORDER BY trade_id").fetchall() == [
        (7, "dip"),
        (8, "flip"),
        (None, None),
    ]


def test_a_booking_does_not_load_the_ledger_again(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Years of trades are too much to have in memory twice."""
    ledger.change(db, ME, add=[ledger.NewTrade(trade(0, 0, "buy", 2, 200))])
    source = loaded(db)
    monkeypatch.setattr(ledger, "load_trades", lambda *_: pytest.fail("loaded again"))
    sale = new(Row(T0 + 9, 111, CLOTH, "sell", 2, 300))
    store.apply(db, ME, source, LedgerChange(rows=[sale]))  # it needs the two that are held


@pytest.mark.parametrize(
    ("row", "purse"),
    [
        (Row(T0 + 9, 111, CLOTH, "sell", 1, 100), 5),  # not there
        (Row(T0 + 9, 111, CLOTH, "buy", 2**31, 100), 5),  # the lines of a forged file added up
        (Row(T0 + 9, 111, CLOTH, "buy", 1, 2**63), 5),
        (Row(T0 + 9, 111, CLOTH, "buy", 1, 100), 2**63),  # the deposits of its auctions
    ],
)
def test_a_booking_that_the_ledger_refuses_writes_nothing(
    db: psycopg.Connection, row: Row, purse: int
) -> None:
    play = clicks(0, 1)
    upload(db, play)
    record = f"AAAA0001-{T0}-1"
    decisions: dict[str, Decision | None] = {record: "booked"}
    change = LedgerChange(rows=[new(row, record)], decisions=decisions, wallet=(purse, T0))
    with pytest.raises(core.LedgerError), db.transaction():
        store.apply(db, ME, loaded(db), change)
    after = loaded(db)
    assert (after.trades, after.links, after.decisions, after.wallet_ts) == ({}, [], {}, 0)


def test_the_number_of_a_booking(db: psycopg.Connection) -> None:
    def book(*ties: Tie, number: int | None = None) -> int | None:
        row = new(Row(T0, 111, CLOTH, "buy", 1, 100), *ties)
        return store.apply(db, ME, loaded(db), LedgerChange(rows=[row]), number=number)

    assert book(Tie("AAAA0001-1-1")) == 1
    assert book(Tie("AAAA0001-1-2")) == 2
    assert book(Tie("AAAA0001-1-3"), number=1) == 1
    # a row of the stock table, or one that is made again: no booking to undo
    assert book() is None
    assert book(Tie("AAAA0001-1-4", 1, at(5))) is None
    assert book(Tie("AAAA0001-1-5")) == 3
    db.execute("DELETE FROM addon_trade WHERE booking = 3")  # undone: its number is free again
    assert book(Tie("AAAA0001-1-6")) == 3
    links = loaded(db).links
    assert {k.booked_at for k in links} == {at(NOW - T0), at(5)}  # the time of the source
    his = LedgerChange(rows=[new(Row(T0, 111, CLOTH, "buy", 1, 100), "BBBB0001-1-1")])
    assert store.apply(db, BOB, loaded(db, BOB), his) == 1  # every user counts from 1


# --- the last bookings (4, "Undo") -------------------------------------------------------


def linked(
    db: psycopg.Connection,
    booking: int,
    side: str,
    *records: str,
    source: str = "addon",
    t: int = 0,
    booked: int = 0,
    qty: int = 1,
) -> int:
    """Writes a trade of the time `t` with its links, as a booking at `booked` does."""
    row = db.execute(
        "INSERT INTO trade (user_id, ts, house_id, sku_id, side, qty, unit_price, total, to_house,"
        " source) VALUES (%s, %s, 111, 1, %s, %s, 100, 100, %s, %s) RETURNING trade_id",
        (ME, at(t), side, qty, 117 if side == "move" else None, source),
    ).fetchone()
    assert row is not None
    for record in records:
        also_linked(db, row[0], booking, record, booked)
    return int(row[0])


def also_linked(
    db: psycopg.Connection, trade_id: int, booking: int, record: str, booked: int
) -> None:
    db.execute(
        "INSERT INTO addon_trade (trade_id, user_id, record_id, booking, booked_at)"
        " VALUES (%s, %s, %s, %s, %s)",
        (trade_id, ME, record, booking, at(booked)),
    )


def test_a_booking_counts_what_the_user_ticked(db: psycopg.Connection) -> None:
    linked(db, 1, "buy", "A-1-5", "A-1-7")  # a purchase and its letter
    for side in ("craft_in", "craft_in", "craft_out"):
        linked(db, 1, side, "A-1-9", "A-1-10")  # one craft
    for _ in range(2):
        linked(db, 1, "vendor_sell", "A-1-12-1")  # one line of a visit, sold out of two houses
    linked(db, 1, "deposit_lost", "A-1-20", "A-1-21", "A-1-22")  # three letters
    linked(db, 1, "adjust", "A-1-25", source="form", qty=-1)  # a sale that is "used by me" now
    # What `fill` found for trades of other bookings or logged by hand, also when the user has
    # edited it since: nobody ticked that.
    linked(db, 1, "buy", "A-1-30", source="addon-fill")
    linked(db, 1, "adjust", "A-1-31", source="form", t=-5)
    linked(db, 1, "move", "A-1-32", source="form")
    linked(db, 1, "buy", "A-1-33-2")  # goods bought at a merchant
    assert store.booking(db, ME, 1) == Booking(1, at(0), 7, at(-5))


def test_the_last_ten_bookings_that_can_be_undone(db: psycopg.Connection) -> None:
    for number in range(1, 14):
        linked(db, number, "buy", f"A-1-{number}", t=number, booked=100 * number)
    linked(db, 13, "adjust", "A-1-13", source="addon-fill", t=0)  # one trade is too old
    assert store.bookings(db, ME, T0 + 1) == [
        Booking(number, at(100 * number), 1, at(number)) for number in range(12, 2, -1)
    ]
    assert [b.number for b in store.bookings(db, ME, T0 + 12)] == [12]
    assert store.booking(db, ME, 13) == Booking(13, at(1_300), 1, at(0))  # however old
    assert store.booking(db, ME, 10**15) is None  # what the body of an undo may say


def test_a_correction_is_an_entry_of_its_own_booking(db: psycopg.Connection) -> None:
    for line in ("A-1-30-1", "A-1-30-2"):
        sale = linked(db, 1, "vendor_sell", line)
        also_linked(db, sale, 2, "A-1-44-1", 50)  # one line of a later visit bought both back
    assert store.bookings(db, ME, T0) == [Booking(2, at(50), 1, at(0)), Booking(1, at(0), 2, at(0))]


def test_goods_brought_for_a_trade_logged_by_hand_are_no_booking(db: psycopg.Connection) -> None:
    linked(db, 4, "buy", "A-1-2-3")
    linked(db, 4, "adjust", "A-1-9", source="addon-fill")
    assert store.bookings(db, ME, T0) == []
    assert store.booking(db, ME, 4) is None
    assert store.booking(db, ME, 5) is None


# --- the page and the user's data --------------------------------------------------------


def test_the_time_of_the_newest_record(db: psycopg.Connection) -> None:
    assert store.newest(db, ME) is None
    refused = clicks(5 * DAY, 1, region="US")
    upload(db, refused)
    assert store.newest(db, ME) is None  # its header is no news
    upload(db, clicks(0, 3, guid=BERT), clicks(DAY, 2, guid=ORK), clicks(60, 5, guid=BERT))
    assert store.newest(db, ME) == at(DAY + 2)
    upload(db, Play(2 * DAY, guid=ORK))  # nor is this one
    upload(db, clicks(4 * DAY, 1, name=None))  # nobody knows yet whose record this is, ...
    assert store.newest(db, ME) == at(DAY + 2)
    upload(db, clicks(3 * DAY, 1), uid=BOB)  # ... and then it is the character of another user
    assert store.newest(db, ME) == at(DAY + 2)
    assert store.newest(db, BOB) == at(3 * DAY + 1)


def without(play: Play, *numbers: int) -> Play:
    """The same session, but these records are lost."""
    play.records = [r for r in play.records if r["n"] not in numbers]
    return play


def missing(db: psycopg.Connection, now: int = NOW) -> list[tuple[int, int, int]]:
    """The gaps, as (start, end, records) with times after `T0`."""
    found = store.gaps(db, ME, now)
    assert all(isinstance(gap, Gap) for gap in found)
    return [(gap.start - T0, gap.end - T0, gap.records) for gap in found]


def test_nothing_is_missing_of_complete_sessions(db: psycopg.Connection) -> None:
    one, _ = example.first_evening()
    upload(db, one, example.second_evening(one))  # with lines of visits, which share a number
    assert missing(db) == []


def test_numbers_that_a_session_lacks(db: psycopg.Connection) -> None:
    """Up to the beginning of the next session of the file; in the last one up to its newest
    record."""
    one = clicks(0, 8)
    one.shop(100, *[(item, -1, 5, 0, 0) for item in (SCALE, POTION, BAG, SWORD)])  # one number
    upload(db, without(one, 2, 3, 7), clicks(2 * DAY, 3, prev=one))
    assert missing(db) == [(0, 2 * DAY, 3)]
    assert store.gaps(db, BOB, NOW) == []


def test_numbers_that_the_last_session_lacks(db: psycopg.Connection) -> None:
    upload(db, without(clicks(0, 9), 2, 9))
    assert missing(db) == [(0, 8, 1)]  # nobody knows of the ninth


def test_the_session_before_tells_how_many_it_had(db: psycopg.Connection) -> None:
    one = clicks(0, 5)
    two = clicks(2 * DAY, 4, prev=one)
    three = clicks(5 * DAY, 1, prev=two)
    upload(db, without(one, 5), three)
    assert missing(db) == [(2 * DAY, 5 * DAY, 4)]  # nobody knows that the first lacks its end
    upload(db, two)
    assert missing(db) == [(0, 2 * DAY, 1)]
    upload(db, clicks(0, 5))
    assert missing(db) == []


def test_the_session_before_had_more_than_its_file_remembers(db: psycopg.Connection) -> None:
    """An older copy of the file was put back: what is here counts, whichever is read first."""
    for db_id in ("AAAA0001", "BBBB0001", "CCCC0001"):
        one, two = clicks(0, 9, db=db_id), clicks(2 * DAY, 1, db=db_id)
        two.header |= {"prev": one.number, "prev_n": 5}
        upload(db, without(one, 7), two)
    assert missing(db) == [(0, 2 * DAY, 3)]


@pytest.mark.parametrize(
    ("apart", "gaps"),
    [
        (DAY, [(0, 9, 1), (DAY + 9, DAY + 12, 1)]),
        (DAY - 1, [(0, DAY + 11, 2)]),
        (-DAY, [(-DAY + 9, 9, 2)]),  # by the time they began, whichever file they are in
    ],
)
def test_gaps_less_than_a_day_apart_are_one(
    db: psycopg.Connection, apart: int, gaps: list[tuple[int, int, int]]
) -> None:
    upload(db, without(clicks(0, 9), 1), without(clicks(9 + apart, 3, db="BBBB0001"), 1))
    assert missing(db) == gaps


def test_a_gap_inside_another_one_does_not_end_it(db: psycopg.Connection) -> None:
    upload(db, without(clicks(0, 9), 1), clicks(5 * DAY, 1))
    upload(db, without(clicks(DAY, 3, db="BBBB0001"), 1))
    assert missing(db) == [(0, 5 * DAY, 2)]


def test_a_file_has_its_own_gaps(db: psycopg.Connection) -> None:
    """Two computers count for themselves, also when both began in the same second."""
    upload(db, without(clicks(0, 4), 2), clicks(0, 4, guid=BERT, db="BBBB0001"))
    upload(db, clicks(DAY, 1, guid=BERT, db="BBBB0001"))
    assert missing(db) == [(0, 4, 1)]


def test_what_was_left_out_on_purpose_is_not_missing(db: psycopg.Connection) -> None:
    now = T0 + 80 * DAY + 1
    old = clicks(0, 5, guid=ORK)
    refused = clicks(DAY, 5, prev=old, region="US")
    foreign = clicks(2 * DAY, 5, prev=refused, guid=BERT)
    ours = clicks(3 * DAY, 1, prev=foreign, guid=ORK)
    upload(db, foreign, uid=BOB, now=now)
    got = upload(db, old, refused, foreign, ours, now=now)
    assert (got.new, got.too_old) == (1, 5)
    assert missing(db, now) == []
    assert missing(db, now - 1) == [(0, DAY, 5)]  # it was not that old yesterday


def test_records_without_content_are_not_missing(db: psycopg.Connection) -> None:
    upload(db, clicks(0, 5))
    db.execute("UPDATE addon_record SET payload = NULL WHERE kind <> 'session'")
    assert missing(db) == []


def test_deleting_the_data_leaves_the_trades(db: psycopg.Connection) -> None:
    mine = Play()
    letter = mine.won(20, 10, 1, 100)
    own = mine.own(30, 5, 1, 100, 60)
    left = mine.won(40, 10, 1, 200)
    upload(db, mine)
    upload(db, clicks(0, 3, guid=BERT), uid=BOB)
    row = new(Row(T0 + 20, 111, CLOTH, "buy", 1, 100), letter, own)
    decided: dict[str, Decision | None] = {letter: "booked", left: "left"}
    store.apply(db, ME, loaded(db), LedgerChange(rows=[row], decisions=decided))
    assert store.delete_data(db, ME) == 3  # the header is not counted
    source = loaded(db)
    assert (source.characters, source.sessions, source.decisions) == ({}, {}, {})
    assert [(k.record_id, k.guid) for k in source.links] == [(letter, None), (own, None)]
    assert len(source.trades) == 1
    assert len(table(db, BOB)) == 4
    assert [row[:2] for row in characters(db)] == [(BERT, BOB)]
    # Uploaded again: what a trade rests on is booked, but only a kind that carries a decision.
    # What was left is asked again.
    assert upload(db, mine).new == 3
    assert loaded(db).decisions == {letter: "booked"}
    assert store.delete_data(db, ME) == 3


def test_a_session_is_forgotten_as_a_whole_after_90_days(db: psycopg.Connection) -> None:
    week = Play(guid=BERT)
    week.close(60)
    letter = week.won(7 * DAY - 60, 60, 1, 100)  # the game restarts once a week
    upload(db, week)
    mine, next_evening = clicks(-60, 2), clicks(HOUR, 1)
    upload(db, mine, next_evening, uid=BOB)
    row = new(Row(T0 + 60, 111, CLOTH, "buy", 1, 100), letter)
    store.apply(db, ME, loaded(db), LedgerChange(rows=[row], decisions={letter: "booked"}))
    now = datetime.fromtimestamp(T0, UTC) + timedelta(days=90)
    assert store.forget_old(db, now) == 3  # of all users, with the header
    assert (len(table(db)), len(table(db, BOB))) == (3, 2)
    assert store.forget_old(db, now + timedelta(seconds=1)) == 3
    assert (len(table(db)), len(table(db, BOB))) == (0, 2)
    # the trade and its link stay, and the old file does not bring the record back
    later = int(now.timestamp()) + 1
    source = loaded(db, now=later)
    assert (len(source.trades), len(source.links)) == (1, 0)
    assert db.execute("SELECT record_id FROM addon_trade").fetchall() == [(letter,)]
    got = upload(db, week, now=later)
    assert (got.new, got.too_old) == (0, 2)
    assert table(db) == {}


@pytest.mark.parametrize(
    "step",
    [
        lambda db: store.save(db, ME, [], NOW),
        lambda db: store.load(db, ME, NOW),
        lambda db: store.delete_data(db, ME),
    ],
    ids=["save", "load", "delete_data"],
)
def test_what_changes_the_data_of_a_user_waits_for_its_turn(
    db: psycopg.Connection, step: Callable[[psycopg.Connection], Any]
) -> None:
    """Two uploads at the same moment would both store a record, or an upload would bring one
    back that the user has just deleted."""

    def free(uid: int) -> Any:
        with psycopg.connect(conftest.require_db_url()) as other:
            row = other.execute(
                "SELECT pg_try_advisory_xact_lock(%s, %s)", (ledger.LEDGER_LOCK, uid)
            ).fetchone()
        assert row is not None
        return row[0]

    assert free(ME)
    step(db)
    assert not free(ME)
    assert free(BOB)
