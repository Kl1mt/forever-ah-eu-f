"""P18: the whole import with heavy files, with hostile ones, and with records that do not say what
the game usually says (spec 13 section 1).

Every reader has tests of its own for these. Here all of them work together, and nothing may end in
an exception: the user would see an error at every visit until he deletes the addon's data. The
files come from `heavy`. Its command sends them in full size and measures the memory, which no test
here does.
"""

from __future__ import annotations

import base64
import json
import random
import zlib
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping
from datetime import UTC, datetime
from time import process_time
from typing import Any, NamedTuple

import psycopg
import pytest
from fastapi.testclient import TestClient

from fah.addon import booking, chunks, inbox, report
from fah.addon.chunks import (
    CLOCK_SLACK,
    EARLIEST,
    HEADER,
    KINDS,
    MAX_NUMBER,
    MAX_TEXT,
    MAX_UNITS,
    NEEDED,
    STATE,
    TIME,
    Check,
    read_parts,
)
from fah.addon.interpret import interpret
from fah.addon.model import DAY, LedgerChange, Link, Opened, Request
from fah.addon.store import MAX_CONTENT
from fah.api import addon, auth
from fah.api.app import create_app, make_pool
from fah.api.common import to_json
from fah.db.migrate import migrate
from fah.ledger.core import LedgerError, Trade
from tests import conftest
from tests.addon import heavy
from tests.addon.evenings import CATALOGUE, SETS, Player
from tests.addon.records import CLOTH, NOW, Play, World, trade
from tests.test_api import BASE, CSRF, PASSWORD, _settings

Make = Callable[..., list[bytes]]
Body = dict[str, Any]  # a JSON object of the saved file


def save(world: World, files: Iterable[bytes]) -> None:
    for raw in files:
        for part in read_parts(raw, NOW):
            assert part is not None
            world.save(part)


# --- time --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "make",
    [
        heavy.evenings,
        heavy.two_computers,
        heavy.equal_letters,
        heavy.one_minute,
        heavy.purchase_chain,
        heavy.no_answers,
        heavy.no_numbers,
        heavy.two_houses,
        heavy.characters,
    ],
)
def test_no_file_keeps_the_server_busy(make: Make) -> None:
    """Up to 60,000 records, beside a ledger of 20,000 trades. Two seconds or three are enough; a
    loop inside a loop takes a minute."""
    trades = [trade(i, 10 * i - 5 * DAY, "buy", 5, 500, sku=40) for i in range(1, 20_001)]
    world = World(catalogue=heavy.CATALOGUE, trades=trades)
    at = datetime.fromtimestamp(NOW, UTC)
    world.links = [Link(t.trade_id, f"OLD-{t.trade_id}", None, None, 1, at, None) for t in trades]
    save(world, make())
    source = world.source()
    begin = process_time()
    opened = booking.review(source, interpret(source))
    booking.book(opened, booking.defaults(opened.found))
    booking.book(opened, Request({}, {}, {}, wallet=False))
    assert process_time() - begin < 10


# --- through the real API ----------------------------------------------------------------


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    """The admin, on a server that knows the items of `heavy`, at the time of its files."""
    settings = _settings(tmp_path_factory.mktemp("data"), conftest.require_db_url())
    with psycopg.connect(settings.database_url.get(), autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        migrate(conn)
        heavy.write_items(conn)
    pool = make_pool(settings, open_now=True)
    app = create_app(settings, pool=pool)
    app.state.rate = app.state.write_rate = auth.RateLimit(100_000)
    with (
        pytest.MonkeyPatch.context() as patch,
        TestClient(app, base_url=BASE, headers=CSRF) as client,
    ):
        patch.setattr(addon, "utc_now", lambda: datetime.fromtimestamp(NOW, UTC))
        login = {"username": "admin", "password": PASSWORD}
        assert client.post("/api/login", json=login).status_code == 200
        yield client
    pool.close()


@pytest.fixture
def me(client: TestClient) -> TestClient:
    """Without records and trades."""
    with psycopg.connect(conftest.require_db_url(), autocommit=True) as conn:
        conn.execute(
            "TRUNCATE addon_character, addon_record, addon_trade, trade RESTART IDENTITY CASCADE"
        )
    return client


def listed(answer: Any) -> tuple[dict[str, int], dict[str, int]]:
    """The entries of an inbox by kind, and by reason what it says is not booked."""
    entries, notes = answer["entries"], answer["not_booked"]
    return Counter(e["kind"] for e in entries), Counter(n["reason"] for n in notes)


@pytest.mark.db
@pytest.mark.parametrize(
    ("make", "n", "entries", "notes"),
    [
        (heavy.evenings, 1, {"purchase": 300, "craft": 10}, {}),
        (heavy.merchants, 60, {"craft": 60, "merchant": 60}, {}),
        (heavy.small_lots, 60, {"purchase": 60}, {}),
        (heavy.two_computers, 40, {"sale": 40}, {}),
        (heavy.equal_letters, 120, {"sale": 120}, {}),
        (heavy.one_minute, 60, {"purchase": 60}, {}),
        (heavy.purchase_chain, 60, {"purchase": 60}, {}),
        (heavy.one_second, 40, {"sale": 40}, {}),
        (heavy.characters, 40, {"sale": 40}, {}),
        (heavy.sales, 40, {"sale": 40}, {}),
        (heavy.long_recipes, 10, {"craft": 10}, {}),
        (heavy.rich, 40, {"purchase": 1}, {}),
        (heavy.no_answers, 80, {}, {"no_answer": 40}),
        (heavy.no_numbers, 80, {}, {}),
        (heavy.full_letters, 20, {}, {"item": 20}),
        (heavy.long_texts, 20, {}, {}),
        (heavy.full_recipes, 20, {}, {}),
        (heavy.full_bags, 100, {}, {}),
    ],
)
def test_a_file_is_stored_booked_and_taken_back(
    me: TestClient, make: Make, n: int, entries: dict[str, int], notes: dict[str, int]
) -> None:
    seen = heavy.visit(me, make(n))
    assert all(not said["skipped"] for said in seen.uploads)
    assert listed(seen.inbox) == (entries, notes)
    assert seen.booked["entries"] == sum(entries.values())
    assert listed(seen.after) == ({}, notes)
    assert seen.undone == seen.inbox


@pytest.mark.db
@pytest.mark.parametrize(
    ("make", "what", "choices"),
    [(heavy.two_houses, "house", 2), (heavy.variants, "sku", 100), (heavy.strange_names, "sku", 0)],
)
def test_what_nobody_can_know_is_asked(me: TestClient, make: Make, what: str, choices: int) -> None:
    seen = heavy.visit(me, make(40))
    assert {(q["what"], len(q["choices"])) for q in seen.inbox["questions"]} == {(what, choices)}
    assert len(seen.inbox["entries"]) >= 39
    assert seen.booked == {"booking": None, "entries": 0}


@pytest.mark.db
def test_two_logins_that_name_each_other(me: TestClient) -> None:
    """And one that names itself. The readers follow `prev` from login to login."""
    first, second, third = plays = [Play(s) for s in (0, 1_000, 2_000)]
    for play, before in ((first, second), (second, first), (third, third)):
        play.header |= {"prev": before.number, "prev_n": 1}
        play.letter(5_000, 4_000, **heavy.sold("Item 020", play.number % 1_000_000))
    seen = heavy.visit(me, [heavy.written(*plays)])
    assert (listed(seen.inbox), seen.inbox["missing"]) == (({"sale": 3}, {}), [])


@pytest.mark.db
def test_lists_longer_than_any_in_the_game_cost_their_record(me: TestClient) -> None:
    seen = heavy.visit(me, heavy.long_lists(10))
    assert [said["skipped"] for said in seen.uploads] == [{"value out of range": 10}] * 2
    assert listed(seen.inbox) == ({}, {})


@pytest.mark.db
@pytest.mark.parametrize(
    ("make", "limit", "why"),
    [
        (heavy.many_lines, ("MAX_RECORDS", 50_000), "notes"),
        (heavy.many_sessions, ("MAX_SESSIONS", 100), "notes from more logins"),
        (heavy.full_bags, ("MAX_CHARACTERS", 100), "more characters"),
    ],
)
def test_nothing_is_kept_of_a_file_over_a_limit(
    me: TestClient, monkeypatch: pytest.MonkeyPatch, make: Make, limit: tuple[str, int], why: str
) -> None:
    monkeypatch.setattr(chunks, *limit)
    before = me.get("/api/addon/inbox").json()
    said = me.post("/api/addon/upload", content=make(101)[0])
    assert said.status_code == 400 and why in said.json()["error"]
    assert me.get("/api/addon/inbox").json() == before


# --- records that say little, or what cannot be ------------------------------------------


class Evenings(NamedTuple):
    parts: list[Body]  # of the saved files
    now: int
    logged: list[Trade]  # by hand


@pytest.fixture(scope="module")
def evenings() -> Evenings:
    """Four evenings of a user of whom nothing is regular, and the answers that the simulated game
    never gives."""
    player = Player(3, SETS[8])
    player.play()
    play = Play(db="CCCC0003")
    play.open(0)
    for t, answer in ((10, "quote_no"), (20, "buy_no")):
        play.add(t, "buy", item=CLOTH, qty=5)
        play.add(t, "quote", unit=20, total=100)
        play.add(t + 1, "buy_yes", item=CLOTH, qty=5)
        play.add(t + 2, answer)
    play.post(30, 5, 25)
    play.add(31, "post_no")
    play.add(32, "refused", code=10)
    play.add(33, "gold", gold=700)
    play.add(34, "error", where="Mail", text="attempt to index a nil value")
    files = [heavy.written(play), *(pc.file() for pc in player.pcs)]
    parts = [part for raw in files for part in unpacked(raw)]
    assert {r["k"] for part in parts for r in part["r"]} == set(KINDS)
    return Evenings(parts, player.realm.now, list(player.written.values()))


def unpacked(raw: bytes) -> Iterator[Body]:
    """The parts of a saved file."""
    for text in chunks.MARK.findall(raw):
        yield json.loads(zlib.decompress(base64.b64decode(text)))


def shown(answer: Body) -> None:
    """What the API can send, whole numbers of 64 bits, and none that is infinite: `to_json` would
    make a null of it."""
    to_json(answer)
    json.dumps(answer, allow_nan=False, default=str)


def look(world: World, now: int) -> Opened:
    """A visit to the page."""
    source = world.source(now)
    opened = booking.review(source, interpret(source))
    item = dict.fromkeys(("item_id", "name", "suffix_name", "bonus_key", "quality", "icon"))
    page = inbox.page(
        opened,
        plans={},
        gaps=[],
        bookings=[],
        newest=None,
        offered=None,
        items=defaultdict(lambda: item),
    )
    shown(page)
    return opened


def preview(opened: Opened, change: LedgerChange | LedgerError) -> None:
    item = dict.fromkeys(("item_id", "name", "suffix_name", "bonus_key", "quality", "icon"))
    shown(inbox.preview(opened, change, defaultdict(lambda: item)))


def whole_way(parts: Iterable[Body], now: int, logged: Iterable[Trade] = ()) -> None:
    """The report of the command line; then the page, a booking of all that is ticked, and its
    undo, which leaves the ledger as it was."""
    files = [part for body in parts for part in read_parts(heavy.packed(body), now) if part]
    source = report.source_of(files, now)
    found = interpret(source)
    for lines in (
        report.describe(files, records=True),
        report.lists(source, found),
        report.counts(source, found),
    ):
        assert "\n".join(lines)
    world = World(catalogue=CATALOGUE, trades=logged)
    for part in files:
        world.save(part)
    before = dict(world.trades)
    opened = look(world, now)
    try:
        change = booking.book(opened, booking.defaults(opened.found))
    except LedgerError as error:
        preview(opened, error)
        return
    preview(opened, change)
    number = world.apply(change, now=now)
    opened = look(world, now)
    undo = booking.undo(opened.source, opened.found, number)
    preview(opened, undo)
    world.apply(undo, number, now)
    assert world.trades == before


def without(parts: Iterable[Body], lost: Callable[[str, str], bool]) -> Iterator[Body]:
    """The parts without the fields that `lost` names by kind and name, as far as the reader takes
    a record without them."""
    for part in parts:
        yield part | {
            "r": [
                {
                    name: value
                    for name, value in r.items()
                    if name not in KINDS[r["k"]]
                    or name in NEEDED.get(r["k"], ())
                    or not lost(r["k"], name)
                }
                for r in part["r"]
            ]
        }


@pytest.mark.parametrize(
    ("kind", "name"),
    [
        (kind, name)
        for kind, fields in KINDS.items()
        for name in fields
        if name not in NEEDED.get(kind, ())
    ],
)
def test_a_field_that_the_game_never_gives(evenings: Evenings, kind: str, name: str) -> None:
    parts = without(evenings.parts, lambda k, field: (k, field) == (kind, name))
    whole_way(parts, evenings.now, evenings.logged)


@pytest.mark.parametrize("seed", range(20))
def test_a_tenth_of_all_fields_missing(evenings: Evenings, seed: int) -> None:
    rnd = random.Random(seed)
    parts = without(evenings.parts, lambda *_: rnd.random() < 0.1)
    whole_way(parts, evenings.now, evenings.logged)


# What the reader takes and no game says, for every kind of field that it knows.
ROWS: tuple[list[Any], ...] = (
    *([None] * n for n in (2, 3, 4, 6)),
    [1, MAX_UNITS],  # item and units: of a recipe, or what a craft gave back
    [MAX_NUMBER, 1],
    [1, None, MAX_UNITS],  # with its link: what a character holds
    [MAX_NUMBER, "item:", 1],
    [1, 0, MAX_NUMBER],  # what `probe` measured
    [1, "", MAX_UNITS, "Cloth"],  # with link and name: of a letter
    [None, "item:1", 1, ""],
    [1, "", -MAX_UNITS, MAX_NUMBER, 0, 0],  # a line of a visit to a merchant
    [1, None, MAX_UNITS, 0, MAX_NUMBER, 1],
    [1, None, 1, 1, MAX_NUMBER, MAX_UNITS],
)
ABSURD: tuple[Any, ...] = (
    *(0, 1, 2, 3, -1, 0.5, 29.99999, 31, MAX_UNITS, -MAX_UNITS, 2**31, 2**53, MAX_NUMBER),
    *(EARLIEST, NOW, NOW + CLOCK_SLACK),
    *("", " ", "x" * MAX_TEXT, "Cloth", "Horde", "sold", "won", "seller", "0-0"),
    *("item:", "item:0", "item:1", "item:" + "9" * 290, "item:1::::::::::::30:1:2"),
    *([], [1434], [MAX_NUMBER] * 30),
    *([row] * n for row in ROWS for n in (1, 16)),
    *ROWS,
)


def odd(rnd: random.Random, told: Body, known: Mapping[str, Check]) -> Body:
    """One field in twenty says something absurd, also one that was not there."""
    return told | {
        name: rnd.choice([value for value in ABSURD if check(value)])
        for name, check in known.items()
        if rnd.random() < 0.05
    }


def absurd(rnd: random.Random, parts: Iterable[Body]) -> Iterator[Body]:
    header = {name: check for name, check in HEADER.items() if name != "guid"}
    for part in parts:
        yield part | {
            "s": {s: odd(rnd, told, header) for s, told in part["s"].items()},
            "r": [odd(rnd, r, KINDS[r["k"]] | {"t": TIME}) for r in part["r"]],
            "st": {
                guid: {what: odd(rnd, told, STATE[what]) for what, told in state.items()}
                for guid, state in part.get("st", {}).items()
            },
        }


def test_the_most_money_that_the_records_of_a_user_can_name() -> None:
    """All letters of a purchase are one entry. The page cannot show a sum above 2^53, and one
    above 64 bits would be an error at every visit."""
    world = World(catalogue=heavy.CATALOGUE)
    save(world, heavy.rich(MAX_CONTENT))
    [entry] = look(world, NOW).found.proposals
    assert entry.rows[0].total == MAX_CONTENT * MAX_NUMBER < 2**53


@pytest.mark.parametrize("seed", range(20))
def test_values_that_no_game_says(evenings: Evenings, seed: int) -> None:
    parts = absurd(random.Random(seed), evenings.parts)
    whole_way(parts, evenings.now, evenings.logged)


@pytest.mark.db
@pytest.mark.parametrize("seed", range(3))
def test_the_database_takes_them_too(me: TestClient, seed: int) -> None:
    rnd = random.Random(seed)
    files = [heavy.evenings(1), heavy.merchants(60)]
    for [raw] in files:
        heavy.visit(me, [heavy.packed(part) for part in absurd(rnd, unpacked(raw))])


@pytest.mark.db
def test_characters_of_whom_little_is_known(me: TestClient) -> None:
    """Each of them lacks another field of its header."""
    plays: list[Play] = []
    for i, name in enumerate(HEADER):
        play = Play(1_000 * i, guid=f"Player-4711-0B{i:06X}", prev=plays[-1] if plays else None)
        play.letter(50_000, 40_000, **heavy.sold("Item 020", 100))
        play.look(50_000, gold=500)
        if name != "guid":
            play.header.pop(name, None)
        plays.append(play)
    seen = heavy.visit(me, [heavy.written(*plays)])
    [said] = seen.uploads
    assert Counter(c["result"] for c in said["characters"]) == {"accepted": 10, "off": 3}
    assert listed(seen.inbox) == ({"sale": 10}, {})
