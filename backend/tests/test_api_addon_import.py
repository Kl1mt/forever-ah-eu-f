"""P18: the endpoints of the import (spec 13 sections 1, 4 and 6), through the real app.

What the rules find is tested in `tests/addon`; here is what an endpoint adds to them: whose data
it is, what a request may say, what is written and when, and that only one of them works at a
time. Every answer is checked against its type in `frontend/src/lib/api.ts`.
"""

from __future__ import annotations

import socket
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from http.client import HTTPResponse
from pathlib import Path
from typing import Any

import psycopg
import pytest
import uvicorn
from fastapi import Request
from fastapi.testclient import TestClient
from psycopg.pq import TransactionStatus

from fah.addon import inbox as answers
from fah.addon import plans, store
from fah.addon.model import DAY
from fah.api import addon, auth, places
from fah.api import ledger as ledger_api
from fah.api.app import MAX_BODIES, MAX_BODY_BYTES, create_app, make_pool
from fah.api.routes import get_conn, user_id
from fah.db import users
from fah.db.migrate import migrate
from fah.ledger import store as ledger
from fah.ledger.core import Trade
from tests import conftest
from tests.addon import example
from tests.addon.records import (
    ALDA,
    BAG,
    BERT,
    BOLT,
    CATALOGUE,
    CLOTH,
    HOUR,
    LEATHER,
    NOW,
    POTION,
    SKUS,
    STEW,
    SUFFIXES,
    SWORD,
    T0,
    THREAD,
    TUNIC,
    Play,
    saved,
    trade,
)
from tests.addon.test_import_inbox import EXAMPLE, check, declared, iso
from tests.addon.test_import_plans import craft_plan, plan
from tests.test_api import BASE, CSRF, PASSWORD, _settings

pytestmark = pytest.mark.db

ME, BOB = 1, 2
BOB_PW = "bob's long password"
UPLOAD, INBOX, BOOK, UNDO = (f"/api/addon/{name}" for name in ("upload", "inbox", "book", "undo"))
WHO, DATA = f"/api/addon/characters/{ALDA}", "/api/addon/data"
CSV = "/api/trades/import"
CALLS = [
    ("POST", UPLOAD),
    ("GET", INBOX),
    ("POST", BOOK),
    ("POST", UNDO),
    ("PUT", WHO),
    ("DELETE", DATA),
]
CHANGED = "the list has changed; load it again"
RUNNING = "another import is running; try again in a moment"

Clock = Callable[[int], None]


# --- the server --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Any]:
    """The app on a database with the users admin and bob and the items of the examples."""
    settings = _settings(tmp_path_factory.mktemp("data"), conftest.require_db_url())
    with psycopg.connect(settings.database_url.get(), autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        migrate(conn)
        assert users.create_user(conn, "bob", auth.hash_password(BOB_PW)).user_id == BOB
        write_items(conn)
    pool = make_pool(settings, open_now=True)
    try:
        yield create_app(settings, pool=pool)
    finally:
        pool.close()


def write_items(conn: psycopg.Connection) -> None:
    """The items of `tests.addon.records`, with the names and pictures of the example."""
    shown = {i["item_id"]: i for i in EXAMPLE["inbox"]["items"].values()}
    for item in {item for item, _ in SKUS}:
        known = shown.get(item, {"name": "Thread", "quality": 1, "icon": None})
        bulk, sell = item in CATALOGUE.commodities, CATALOGUE.vendor_sell.get(item)
        conn.execute(
            "INSERT INTO item (item_id, name, quality, icon, is_commodity, vendor_sell)"
            " VALUES (%s, %s, %s, %s, %s, %s)",
            (item, known["name"], known["quality"], known["icon"], bulk, sell),
        )
    for (item, bonus), sku in SKUS.items():
        suffix = SUFFIXES[bonus][1].removeprefix("Tunic ") if item == TUNIC else None
        conn.execute(
            "INSERT INTO sku (sku_id, item_id, bonus_key, suffix_name) VALUES (%s, %s, %s, %s)",
            (sku, item, bonus, suffix),
        )
    conn.execute("INSERT INTO vendor_item (item_id, price) VALUES (%s, 10)", (THREAD,))


@pytest.fixture(scope="module")
def clients(app: Any) -> Iterator[tuple[TestClient, TestClient]]:
    """The admin and bob, logged in. All their threads share one event loop, as on a server."""
    with _client(app, "admin", PASSWORD) as me:
        bob = _client(app, "bob", BOB_PW)
        bob.portal = me.portal
        yield me, bob


def _client(app: Any, name: str, password: str) -> TestClient:
    c = TestClient(app, base_url=BASE, headers=CSRF, raise_server_exceptions=False)
    r = c.post("/api/login", json={"username": name, "password": password})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def db(app: Any) -> Iterator[psycopg.Connection]:
    """Without records, trades and settings of any user. Ids begin at 1."""
    app.state.rate = app.state.write_rate = auth.RateLimit(100_000)
    with psycopg.connect(conftest.require_db_url(), autocommit=True) as conn:
        conn.execute(
            "TRUNCATE trade, trade_advice, wallet_log, user_setting, opportunity,"
            " addon_character, addon_record, addon_trade RESTART IDENTITY CASCADE"
        )
        yield conn


@pytest.fixture
def me(clients: tuple[TestClient, TestClient], db: psycopg.Connection) -> TestClient:
    return clients[0]


@pytest.fixture
def bob(clients: tuple[TestClient, TestClient], db: psycopg.Connection) -> TestClient:
    return clients[1]


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    """Sets the time, in Unix seconds, for the import and for trades logged by hand."""

    def set_to(now: int) -> None:
        for module in (addon, ledger_api):
            monkeypatch.setattr(module, "utc_now", lambda: datetime.fromtimestamp(now, UTC))

    set_to(NOW)
    return set_to


@pytest.fixture(autouse=True)
def nothing_is_held() -> Iterator[None]:
    """Whatever a test has asked, and however that ended, the next request gets its turn."""
    yield
    until(lambda: not any(places._queues.values()))
    until(lambda: not addon._working.locked() and addon._bodies._value == 2)
    until(lambda: not any(own.locked() for own in places._own.values()))


def until(true: Callable[[], bool]) -> None:
    end = time.monotonic() + 10
    while not true():
        assert time.monotonic() < end, "waited in vain"
        time.sleep(0.01)


@pytest.fixture(autouse=True)
def in_a_transaction(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every function of the store wants an open one. Without it the lock of the ledger, for
    example, would end at once, and no answer would show that."""

    def checked(real: Callable[..., Any]) -> Callable[..., Any]:
        def call(conn: psycopg.Connection, *args: Any, **more: Any) -> Any:
            assert conn.info.transaction_status == TransactionStatus.INTRANS
            return real(conn, *args, **more)

        return call

    # Not `newest`: other pages ask it too, and it is one query.
    for name in (
        *("save", "load", "gaps", "bookings", "booking"),
        *("apply", "set_include", "delete_data"),
    ):
        monkeypatch.setattr(store, name, checked(getattr(store, name)))


@pytest.fixture
def addon_dir(app: Any, tmp_path: Path) -> Iterator[Path]:
    """The folder from which the server offers the addon, empty."""
    settings = app.state.settings
    app.state.settings = replace(settings, addon_dir=tmp_path)
    yield tmp_path
    app.state.settings = settings


# --- asking and answering ----------------------------------------------------------------


def got(r: Any, name: str, status: int = 200) -> Any:
    """The answer, which is a `name` of `api.ts`."""
    assert r.status_code == status, r.text
    body = r.json()
    check(body, declared(name), name)
    return body


def refused(r: Any, status: int, error: str) -> None:
    assert (r.status_code, r.json()) == (status, {"error": error})


def upload(c: TestClient, *plays: Play) -> Any:
    kind = {"Content-Type": "application/octet-stream"}  # as the page sends it
    return got(c.post(UPLOAD, content=saved(*plays), headers=kind), "AddonUpload")


def inbox(c: TestClient) -> Any:
    return got(c.get(INBOX), "AddonInbox")


def keys(listed: Any) -> list[str]:
    return [entry["key"] for entry in listed["entries"]]


def request(listed: Any, answers: Any, **more: Any) -> Any:
    """An `AddonBookRequest` for this list."""
    body = {"rev": listed["rev"], "answers": answers, "costs": {}, "stock": {}, "wallet": False}
    check(body | more, declared("AddonBookRequest"), "request")
    return body | more


def booked(c: TestClient, body: Any) -> Any:
    return got(c.post(BOOK, json=body), "AddonBooked")


def preview(c: TestClient, body: Any) -> Any:
    return got(c.post(f"{BOOK}?dry_run=true", json=body), "AddonPreview")


def undone(c: TestClient, body: Any) -> Any:
    check(body, declared("AddonUndoRequest"), "undo")
    return got(c.post(UNDO, json=body), "AddonUndone")


def last_booking(c: TestClient) -> Any:
    """What the page sends to undo the newest booking."""
    last = inbox(c)["bookings"][0]
    return {"booking": last["booking"], "at": last["at"]}


def log_by_hand(c: TestClient, t: Trade) -> None:
    logged = {"ts": t.ts.isoformat(), "house_id": t.house_id, "sku_id": t.sku_id}
    r = c.post("/api/trades", json=logged | {"side": t.side, "qty": t.qty, "total": t.total})
    assert r.status_code == 201, r.text


def tables(db: psycopg.Connection) -> dict[str, list[Any]]:
    """Everything that a request of the import can write."""
    out = {}
    for name in (
        *("trade", "trade_advice", "wallet_log"),
        *("addon_character", "addon_record", "addon_trade"),
    ):
        rows = db.execute(f"SELECT to_jsonb(t) FROM {name} t ORDER BY to_jsonb(t)::text")  # noqa: S608
        out[name] = [row for (row,) in rows]
    return out


def trades(db: psycopg.Connection, uid: int = ME) -> list[tuple[Any, ...]]:
    return db.execute(
        "SELECT side, sku_id, qty, total, source FROM trade WHERE user_id = %s"
        " ORDER BY ts, trade_id",
        (uid,),
    ).fetchall()


BOOKED: dict[str, Any] = {"do": "book"}
LEFT: dict[str, Any] = {"do": "leave"}


def shopping(s: int = 0, **header: Any) -> tuple[Play, str, str]:
    """Ten records of two purchases, 10 cloth for 1,000 and 5 leather for 500, and their keys."""
    play = Play(s, **header)
    play.open(s)
    cloth = play.buy(s + 10, 10, 1_000)
    leather = play.buy(s + 20, 5, 500, LEATHER)
    play.close(s + 30)
    return play, f"purchase:{cloth}", f"purchase:{leather}"


# --- the two evenings behind the example -------------------------------------------------


def test_both_evenings(
    me: TestClient, db: psycopg.Connection, clock: Clock, addon_dir: Path
) -> None:
    """The records of `example.py` give the answers of the example. Invented there, and so not
    the same here: `rev`, `missing` and the numbers of the bookings."""
    (addon_dir / addon.NAME).mkdir()
    (addon_dir / addon.NAME / f"{addon.NAME}.toc").write_text("## Version: 1.0\n")
    users.write_settings(db, ME, {"trade_blackwater": True})
    db.execute("SELECT setval('trade_trade_id_seq', 296, false)")
    ledger.change(db, ME, add=[ledger.NewTrade(t) for t in example.HELD])

    clock(example.BOOKED)
    first, tunic = example.first_evening()
    upload(me, first)
    listed = inbox(me)
    for_me, cloth = keys(listed)
    assert for_me == f"purchase:{tunic}"
    body = request(listed, {for_me: LEFT, cloth: BOOKED})
    assert booked(me, body) == {"booking": 1, "entries": 1}

    db.execute("SELECT setval('trade_trade_id_seq', 311, false)")
    plan(db, 600, opp_id=81234, sku_id=BOLT, exp_profit=3_700, cons_profit=2_900)
    clock(example.NOW)
    for t in example.BY_HAND:
        log_by_hand(me, t)
    assert upload(me, first, example.second_evening(first)) == {
        "damaged": 0,
        "new": 34,
        "known": 8,
        "changed": 0,
        "too_old": 0,
        "skipped": {},
        "left_over": 0,
        "characters": [{"name": "Testalda Beispiel", "faction": "Alliance", "result": "accepted"}],
    }
    listed = inbox(me)
    (before,) = listed["bookings"]
    assert before == EXAMPLE["inbox"]["bookings"][0] | {"booking": 1}
    invented = {"rev": listed["rev"], "missing": [], "bookings": [before]}
    assert listed == EXAMPLE["inbox"] | invented

    body = EXAMPLE["request"] | {"rev": listed["rev"]}
    old = tables(db)["trade"]
    assert preview(me, body) == EXAMPLE["preview"]
    assert booked(me, body) == EXAMPLE["booked"] | {"booking": 2}
    after = inbox(me)
    assert (after["entries"], after["gold"]) == ([], None)
    assert after["stock"] == [
        {"sku_id": CLOTH, "ledger": 0, "game": 11},
        {"sku_id": BAG, "ledger": 3, "game": 8},
        {"sku_id": POTION, "ledger": 10, "game": 0},
    ]
    assert after["stock_equal"] == 4  # bolts, thread, stew and the sword
    assert [(n["reason"], n["kind"]) for n in after["not_booked"]] == [
        ("deposit", "lost"),
        ("left", "merchant"),
        ("left", "purchase"),
    ]
    now = {"booking": 2, "at": iso(example.NOW)}
    assert after["bookings"] == [now | {"entries": 9}, before]
    followed = db.execute(
        "SELECT trade_id, opp_id, t.strategy, exp_profit, cons_profit"
        " FROM trade t JOIN trade_advice USING (trade_id, opp_id)"
    )
    assert followed.fetchall() == [(313, 81234, "dip", 3_700, 2_900)]

    # An entry of "Not booked" comes back alone, a booking as a whole. What the user has entered
    # in the stock table stays, and so does the gold.
    left = after["not_booked"][2]["key"]
    assert undone(me, {"keys": [left]}) == EXAMPLE["undone"]
    assert keys(inbox(me)) == [left]
    assert undone(me, now) == {"opened": 12}
    again = inbox(me)
    assert [entry for entry in again["entries"] if entry["key"] != left] == [
        entry for entry in listed["entries"] if body["answers"][entry["key"]]["do"] == "book"
    ]
    assert (again["bookings"], again["gold"]) == ([before], None)
    assert db.execute("SELECT copper FROM wallet_log").fetchall() == [(1_669_280,)]
    (stew,) = [row for row in tables(db)["trade"] if row not in old]
    assert (stew["side"], stew["sku_id"], stew["qty"], stew["total"]) == ("adjust", STEW, 3, 450)
    assert len(tables(db)["trade"]) == len(old) + 1


# --- an upload ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("file", "why"),
    [
        (b"", "no data of the addon found in this file"),
        (b"ForeverAHTraderDB = {}", "no data of the addon found in this file"),
        (saved(Play(), form=2), "this file comes from a newer version of the addon"),
        (saved(Play()) * 401, "this file holds more parts than the addon writes"),
    ],
)
def test_a_file_that_cannot_be_read(me: TestClient, file: bytes, why: str) -> None:
    refused(me.post(UPLOAD, content=file), 400, why)
    assert inbox(me)["characters"] == []


def test_the_file_may_have_8_million_bytes(me: TestClient) -> None:
    file = saved(shopping()[0])
    large = file + b" " * (8_000_000 - len(file))
    assert got(me.post(UPLOAD, content=large), "AddonUpload")["new"] == 10
    refused(me.post(UPLOAD, content=large + b" "), 413, "request body too large")


def test_nothing_is_stored_of_a_file_that_fails_at_its_end(
    me: TestClient, db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store, "MAX_RECORDS", 9)
    before = tables(db)
    r = me.post(UPLOAD, content=saved(shopping()[0]))
    assert (r.status_code, r.json()["error"][:32]) == (400, "the server holds too many notes ")
    assert tables(db) == before


def test_the_same_file_twice(me: TestClient, db: psycopg.Connection) -> None:
    play, cloth, leather = shopping()
    assert upload(me, play)["new"] == 10
    listed = inbox(me)
    again = upload(me, play)
    assert (again["new"], again["known"]) == (0, 10)
    assert inbox(me) == listed
    booked(me, request(listed, {cloth: BOOKED, leather: LEFT}))
    upload(me, play)
    assert keys(inbox(me)) == []
    assert len(trades(db)) == 1


def test_a_trade_that_was_deleted_or_edited_is_not_proposed_again(
    me: TestClient, db: psycopg.Connection
) -> None:
    play, cloth, leather = shopping()
    upload(me, play)
    booked(me, request(inbox(me), {cloth: BOOKED, leather: BOOKED}))
    assert me.delete("/api/trades/1").status_code == 200
    edited = {"ts": iso(T0 + 22), "house_id": 111, "sku_id": LEATHER, "side": "buy", "qty": 4}
    assert me.put("/api/trades/2", json=edited | {"total": 300}).status_code == 200
    upload(me, play)
    listed = inbox(me)
    assert keys(listed) == []
    assert [(n["key"], n["reason"]) for n in listed["not_booked"]] == [(cloth, "deleted")]
    assert trades(db) == [("buy", LEATHER, 4, 300, "form")]


def test_deleted_data_that_comes_again(me: TestClient, db: psycopg.Connection) -> None:
    """What was booked is not proposed until that is undone, what was left out is asked again."""
    play, cloth, leather = shopping()
    upload(me, play)
    booked(me, request(inbox(me), {cloth: BOOKED, leather: LEFT}))
    r = me.delete(DATA)
    assert (r.status_code, r.json()) == (200, {"deleted": 10})
    listed = inbox(me)
    assert (listed["characters"], listed["addon_ts"], keys(listed)) == ([], None, [])
    assert trades(db) == [("buy", CLOTH, 10, 1_000, "addon")]
    assert upload(me, play)["new"] == 10
    assert keys(inbox(me)) == [leather]
    me.delete(DATA)
    assert undone(me, last_booking(me)) == {"opened": 0}  # its records are gone
    assert trades(db) == []
    upload(me, play)
    assert keys(inbox(me)) == [cloth, leather]


def test_a_booked_purchase_whose_letter_comes_a_day_later(
    me: TestClient, db: psycopg.Connection, clock: Clock
) -> None:
    """Neither the letter nor, after 91 days, the old file proposes anything."""
    play, cloth, leather = shopping()
    clock(T0 + HOUR)
    upload(me, play)
    booked(me, request(inbox(me), {cloth: BOOKED, leather: BOOKED}))
    day = Play(DAY, prev=play)
    day.won(DAY + 5, 15, 10, 1_000)
    day.won(DAY + 5, 25, 5, 500, LEATHER)
    clock(T0 + DAY + HOUR)
    upload(me, play, day)
    assert keys(inbox(me)) == []
    clock(T0 + 91 * DAY)
    store.forget_old(db, datetime.fromtimestamp(T0 + 91 * DAY + HOUR, UTC))
    assert tables(db)["addon_record"] == []
    assert upload(me, play, day)["too_old"] == 12
    assert keys(inbox(me)) == []
    assert len(trades(db)) == 2


def test_records_that_are_missing(me: TestClient, clock: Clock) -> None:
    """The page says so as long as the server would still take them."""
    first, _, _ = shopping()
    lost, _, _ = shopping(HOUR, prev=first)
    upload(me, first, shopping(3 * HOUR, prev=lost)[0])
    gap = {"from": iso(T0 + HOUR), "to": iso(T0 + 3 * HOUR), "records": 10}
    assert inbox(me)["missing"] == [gap]
    clock(T0 + HOUR + 80 * DAY)
    assert inbox(me)["missing"] == [gap]
    clock(T0 + HOUR + 80 * DAY + 1)
    assert inbox(me)["missing"] == []


# --- whose data it is --------------------------------------------------------------------

EMPTY: dict[str, Any] = {
    "addon_ts": None,
    "characters": [],
    "missing": [],
    "complete_from": None,
    "behind": False,
    "items": {},
    "questions": [],
    "entries": [],
    "unknown": [],
    "refused": None,
    "stock": [],
    "stock_equal": 0,
    "gold": None,
    "not_booked": [],
    "not_booked_total": 0,
    "bookings": [],
}


def nothing(listed: Any) -> bool:
    """Whether the list says nothing about any record."""
    return bool(listed == EMPTY | {"rev": listed["rev"], "version": listed["version"]})


def test_a_user_without_any_data(me: TestClient, db: psycopg.Connection) -> None:
    listed = inbox(me)
    assert nothing(listed) and listed["version"]["yours"] is None
    before = tables(db)
    body = request(listed, {})
    assert preview(me, body) == {
        "rows": [],
        "changed": [],
        "deleted": [],
        "unknown": [],
        "items": {},
        "refused": None,
    }
    assert booked(me, body) == {"booking": None, "entries": 0}
    assert undone(me, {"keys": []}) == {"opened": 0}
    refused(me.post(UNDO, json={"booking": 1, "at": iso(NOW)}), 404, "no such booking")
    refused(me.put(WHO, json={"include": True}), 404, "no such character")
    assert me.delete(DATA).json() == {"deleted": 0}
    assert tables(db) == before


def test_a_server_without_the_addon_offers_none(me: TestClient, addon_dir: Path) -> None:
    assert inbox(me)["version"] == {"yours": None, "offered": None}


def test_the_data_of_another_user(me: TestClient, bob: TestClient, db: psycopg.Connection) -> None:
    """Bob has my file, my keys and the number of my booking. None of it is his."""
    play, cloth, leather = shopping()
    upload(me, play)
    booked(me, request(inbox(me), {cloth: BOOKED}))
    listed, mine = inbox(me), last_booking(me)
    before = tables(db)
    answer = upload(bob, play)
    assert (answer["new"], answer["characters"][0]["result"]) == (0, "other_user")
    his = inbox(bob)
    assert nothing(his)
    r = bob.post(BOOK, json=request(his, {leather: BOOKED}))
    assert got(r, "AddonAnswerRefusal", 400) == {"error": "no such entry", "key": leather}
    refused(bob.post(UNDO, json=mine), 404, "no such booking")
    refused(bob.post(UNDO, json={"keys": [leather]}), 404, "no such entry")
    refused(bob.put(WHO, json={"include": False}), 404, "no such character")
    assert bob.delete(DATA).json() == {"deleted": 0}
    assert tables(db) == before
    assert inbox(me) == listed


def test_a_user_in_the_address_changes_nothing(
    me: TestClient, bob: TestClient, db: psycopg.Connection
) -> None:
    """The admin sees the trades of another user, but nothing of what the addon has recorded."""
    play, cloth, leather = shopping()
    r = bob.post(f"{UPLOAD}?user=1", content=saved(play))
    assert got(r, "AddonUpload")["characters"][0]["result"] == "accepted"
    listed = got(bob.get(f"{INBOX}?user=1"), "AddonInbox")
    body = request(listed, {cloth: BOOKED, leather: LEFT})
    assert got(bob.post(f"{BOOK}?user=1", json=body), "AddonBooked")["entries"] == 1
    his = last_booking(bob)
    assert me.get("/api/trades?user=2").json()["total"] == 1
    assert me.get("/api/positions?user=2").json()["addon_ts"] is None
    assert bob.get("/api/positions").json()["addon_ts"] == iso(T0 + 30)
    before = tables(db)
    assert nothing(got(me.get(f"{INBOX}?user=2"), "AddonInbox"))
    refused(me.post(f"{UNDO}?user=2", json=his), 404, "no such booking")
    refused(me.post(f"{UNDO}?user=2", json={"keys": [leather]}), 404, "no such entry")
    refused(me.put(f"{WHO}?user=2", json={"include": False}), 404, "no such character")
    assert me.delete(f"{DATA}?user=2").json() == {"deleted": 0}
    assert tables(db) == before


def test_without_a_login(app: Any, db: psycopg.Connection) -> None:
    """Nobody takes a turn or waits for one before the server knows who asks."""
    with TestClient(app, base_url=BASE, headers=CSRF) as c, addon._working:
        for method, path in CALLS:
            refused(c.request(method, path, json={}), 401, "not logged in")


# --- a character -------------------------------------------------------------------------


def test_a_character_is_switched_off_and_on(me: TestClient, db: psycopg.Connection) -> None:
    alda, cloth, leather = shopping()
    alda.look(60, gold=5_000)
    bert, more_cloth, more_leather = shopping(HOUR, guid=BERT)
    upload(me, alda, bert)
    listed = inbox(me)
    assert keys(listed) == [cloth, leather, more_cloth, more_leather]
    assert listed["gold"]["copper"] == 5_000
    r = me.put(WHO, json={"include": False})
    assert (r.status_code, r.json()) == (200, {"guid": ALDA, "include": False})
    without = inbox(me)
    assert (keys(without), without["gold"]) == ([more_cloth, more_leather], None)
    chosen = {who["guid"]: who["include"] for who in without["characters"]}
    assert chosen == {ALDA: False, BERT: True}
    r = me.post(BOOK, json=request(without, {cloth: BOOKED}))
    assert got(r, "AddonAnswerRefusal", 400) == {"error": "no such entry", "key": cloth}
    assert me.put(WHO, json={"include": True}).json() == {"guid": ALDA, "include": True}
    assert inbox(me) == listed


@pytest.mark.parametrize("guid", [BERT, "x", "%00", f"{ALDA}%00", "%FF", "Player-1-0000000a"])
def test_no_such_character(me: TestClient, guid: str) -> None:
    upload(me, shopping()[0])
    r = me.put(f"/api/addon/characters/{guid}", json={"include": False})
    refused(r, 404, "no such character")
    assert inbox(me)["characters"][0]["include"] is True


# --- a booking ---------------------------------------------------------------------------


def test_the_same_request_again(me: TestClient, db: psycopg.Connection) -> None:
    """A browser may send it twice by itself."""
    play, cloth, leather = shopping()
    upload(me, play)
    body = request(inbox(me), {cloth: BOOKED, leather: LEFT})
    assert booked(me, body) == {"booking": 1, "entries": 1}
    before = tables(db)
    refused(me.post(BOOK, json=body), 409, CHANGED)
    refused(me.post(f"{BOOK}?dry_run=true", json=body), 409, CHANGED)
    assert tables(db) == before


@pytest.mark.parametrize("change", ["upload", "undo", "trade", "character", "time"])
def test_the_list_has_changed(
    me: TestClient, db: psycopg.Connection, clock: Clock, change: str
) -> None:
    play, cloth, leather = shopping()
    upload(me, play)
    if change == "undo":
        booked(me, request(inbox(me), {cloth: BOOKED}))
    listed = inbox(me)
    if change == "upload":
        upload(me, play, shopping(HOUR)[0])
    elif change == "undo":
        undone(me, last_booking(me))
    elif change == "trade":
        log_by_hand(me, trade(0, 30, "buy", 5, 400, sku=LEATHER))
    elif change == "character":
        me.put(WHO, json={"include": False})
    else:
        clock(T0 + 80 * DAY + 20)  # the cloth is too old by then
    before = tables(db)
    # Answers that nobody can book are no news then: `rev` is looked at before them.
    body = request(listed, {leather: BOOKED, "purchase:nobody": BOOKED | {"opp_id": 1}})
    refused(me.post(BOOK, json=body), 409, CHANGED)
    assert tables(db) == before


def test_a_dry_run_writes_nothing(me: TestClient, db: psycopg.Connection) -> None:
    play, cloth, leather = shopping()
    play.look(60, gold=700)
    upload(me, play)
    log_by_hand(me, trade(0, 30, "buy", 5, 400, sku=LEATHER))
    opp_id = plan(db, 0).opp_id
    listed = inbox(me)
    before = tables(db)
    chosen = {cloth: BOOKED | {"opp_id": opp_id}, leather: BOOKED | {"hand": "take"}}
    body = request(listed, chosen, wallet=True)
    said = preview(me, body)
    assert [(row["side"], row["qty"], row["total"]) for row in said["rows"]] == [("buy", 10, 1_000)]
    assert [(c["before"]["total"], c["after"]["total"]) for c in said["changed"]] == [(400, 500)]
    assert tables(db) == before
    assert inbox(me) == listed
    # A booking of the same body writes what the dry run has said.
    assert booked(me, body) == {"booking": 1, "entries": 2}
    assert trades(db) == [
        ("buy", CLOTH, 10, 1_000, "addon"),
        ("buy", LEATHER, 5, 500, "form"),
    ]
    assert db.execute("SELECT copper FROM wallet_log").fetchall() == [(700,)]


def test_a_dry_run_that_is_misspelt_books_nothing(me: TestClient, db: psycopg.Connection) -> None:
    play, cloth, _ = shopping()
    upload(me, play)
    r = me.post(f"{BOOK}?dry_run=yess", json=request(inbox(me), {cloth: BOOKED}))
    assert r.status_code == 422
    assert trades(db) == []


def test_answers_that_cannot_be_booked(me: TestClient, db: psycopg.Connection) -> None:
    """The text, and the entry it speaks of. An answer that is missing leaves its entry open."""
    users.write_settings(db, ME, {"trade_blackwater": True})
    play, cloth, leather = shopping()
    sword = f"purchase:{play.won(HOUR, 600, 1, 900, SWORD)}"  # of another computer
    owl = f"sale:{play.sold(HOUR, 700, 1, 4_000, name='Tunic of the Owl')}"
    boots = f"sale:{play.sold(HOUR, 800, 1, 4_000, name='Boots of Nobody')}"
    play.look(HOUR + 10, bags=[(THREAD, 5)])
    upload(me, play)
    opp_id = plan(db, 0).opp_id
    listed = inbox(me)
    assert {q["name"]: (q["what"], q["choices"]) for q in listed["questions"]} == {
        "Sword": ("house", [111, 117]),
        "Tunic of the Owl": ("sku", [101, 102]),
        "Boots of Nobody": ("sku", []),
    }
    before = tables(db)
    nobody = 555  # there is no such item
    for key, more, why in (
        ("purchase:nobody", {}, "no such entry"),
        (sword, {}, "an answer is missing"),
        (sword, {"house_id": 114}, "this house cannot be chosen"),
        (owl, {"sku_id": BAG}, "this item cannot be chosen"),
        (boots, {}, "an answer is missing"),
        (boots, {"sku_id": nobody}, "this item cannot be chosen"),
        (cloth, {"house_id": 111}, "this was not asked"),
        (cloth, {"hand": "take"}, "this trade cannot be chosen"),
        (leather, {"opp_id": opp_id}, "this plan does not belong to the entry"),
    ):
        body = request(listed, {cloth: BOOKED, key: BOOKED | more})
        for path in (BOOK, f"{BOOK}?dry_run=true"):
            r = me.post(path, json=body)
            assert got(r, "AddonAnswerRefusal", 400) == {"error": why, "key": key}, more
    for asked, key, why in (
        (
            {"stock": {str(THREAD): {"do": "used"}}},
            "50",
            "the ledger and the game agree on this item",
        ),
        ({"wallet": True}, "", "there is no gold to enter"),
    ):
        r = me.post(BOOK, json=request(listed, {cloth: BOOKED}, **asked))
        assert got(r, "AddonAnswerRefusal", 400) == {"error": why, "key": key}
    assert tables(db) == before
    # The right answers to the same questions. What has no answer stays open.
    right = {
        cloth: BOOKED | {"opp_id": opp_id},
        sword: BOOKED | {"house_id": 117},
        boots: BOOKED | {"sku_id": BAG},
    }
    body = request(listed, right)
    said = preview(me, body)
    assert str(BAG) not in listed["items"] and str(BAG) in said["items"]
    assert booked(me, body) == {"booking": 1, "entries": 3}
    assert keys(inbox(me)) == [leather, owl]


def test_a_plan_of_another_user_cannot_be_followed(me: TestClient, db: psycopg.Connection) -> None:
    """Crafts are advised to one user, or to all who have not said what they can craft."""
    play = Play()
    play.buy(5, 6, 600)
    play.recipe(10, 100, BAG, 1, [(CLOTH, 6)])
    craft = f"craft:{play.cast(20, 100, 1)}"
    upload(me, play)
    mine, his = craft_plan(db, 1).opp_id, craft_plan(db, 0, owner=BOB).opp_id
    listed = inbox(me)
    assert [e["plan"]["opp_id"] for e in listed["entries"] if e["key"] == craft] == [mine]
    r = me.post(BOOK, json=request(listed, {craft: BOOKED | {"opp_id": his}}))
    why = "this plan does not belong to the entry"
    assert got(r, "AddonAnswerRefusal", 400) == {"error": why, "key": craft}
    assert trades(db) == []


def test_plans_are_looked_up_only_for_an_answer_that_names_one(
    me: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ledger is locked meanwhile."""
    play, cloth, _ = shopping()
    upload(me, play)
    listed = inbox(me)
    monkeypatch.setattr(plans, "fitting", lambda *_: pytest.fail("looked up"))
    assert booked(me, request(listed, {cloth: BOOKED}))["entries"] == 1


def test_the_ledger_refuses_a_booking(me: TestClient, db: psycopg.Connection) -> None:
    """The game says that 5 were bought, not 10, and 8 of these are sold."""
    play = Play()
    bought = f"purchase:{play.buy(10, 5, 500)}"
    upload(me, play)
    log_by_hand(me, trade(0, 20, "buy", 10, 1_000))
    log_by_hand(me, trade(0, HOUR, "sell", 8, 2_000))
    body = request(inbox(me), {bought: BOOKED | {"hand": "take", "row": 1}})
    why = {
        "error": "a trade logged by hand would lack 3 units",
        "trade": {
            **{"trade_id": 2, "ts": iso(T0 + HOUR), "side": "sell", "house_id": 111},
            **{"sku_id": CLOTH, "qty": 8, "total": 2_000},
        },
    }
    before = tables(db)
    assert got(me.post(BOOK, json=body), "AddonRefusal", 400) == why
    said = preview(me, body)
    assert (said.pop("refused"), list(said.pop("items"))) == (why, [str(CLOTH)])
    assert said == {"rows": [], "changed": [], "deleted": [], "unknown": []}
    assert tables(db) == before


@pytest.mark.parametrize("step", ["apply", "booking"])
def test_an_error_in_a_booking_leaves_nothing_behind(
    me: TestClient, db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    """One transaction, also when what goes wrong comes after everything is written."""
    play, cloth, _ = shopping()
    upload(me, play)
    body = request(inbox(me), {cloth: BOOKED})
    before = tables(db)
    real = getattr(store, step)

    def fails(*args: Any, **more: Any) -> None:
        real(*args, **more)
        raise RuntimeError

    with monkeypatch.context() as patched:
        patched.setattr(store, step, fails)
        refused(me.post(BOOK, json=body), 500, "internal error (RuntimeError)")
    assert tables(db) == before
    assert booked(me, body)["entries"] == 1


def test_the_check_says_so_too(me: TestClient, db: psycopg.Connection) -> None:
    """The goods of 3,000 places of a bag at the highest cost are more than JSON can hold."""
    play = Play()
    play.open(0)
    play.look(60, bags=[(CLOTH, 10_000_000)] * 3_000, bank=[], mail=[])
    upload(me, play)
    body = request(inbox(me), {}, stock={str(CLOTH): {"do": "add", "cost": 4_000_000_000}})
    why = "an entry has more units or more gold than the ledger can hold"
    assert preview(me, body)["refused"] == {"error": why, "trade": None}
    assert got(me.post(BOOK, json=body), "AddonRefusal", 400) == {"error": why, "trade": None}
    assert trades(db) == []


def test_the_gold_alone(me: TestClient, db: psycopg.Connection) -> None:
    """There is nothing to undo then."""
    play = Play()
    play.look(60, gold=700)
    play.close(61)
    upload(me, play)
    body = request(inbox(me), {}, wallet=True)
    assert booked(me, body) == {"booking": None, "entries": 0}
    listed = inbox(me)
    assert (listed["gold"], listed["bookings"]) == (None, [])
    refused(me.post(BOOK, json=body), 409, CHANGED)
    assert db.execute("SELECT copper, user_id FROM wallet_log").fetchall() == [(700, ME)]


# --- an undo -----------------------------------------------------------------------------


def test_the_number_and_the_time_of_a_booking(
    me: TestClient, db: psycopg.Connection, clock: Clock
) -> None:
    """Numbers are used again after an undo, so the page may show a booking that is another now."""
    play, cloth, leather = shopping()
    upload(me, play)
    assert booked(me, request(inbox(me), {cloth: BOOKED})) == {"booking": 1, "entries": 1}
    old = {"booking": 1, "at": iso(NOW)}
    assert undone(me, old) == {"opened": 1}
    refused(me.post(UNDO, json=old), 404, "no such booking")
    clock(NOW + 60)
    assert booked(me, request(inbox(me), {leather: BOOKED})) == {"booking": 1, "entries": 1}
    before = tables(db)
    refused(me.post(UNDO, json=old), 409, CHANGED)
    refused(me.post(UNDO, json={"booking": 2, "at": iso(NOW + 60)}), 404, "no such booking")
    assert tables(db) == before
    elsewhere = iso(NOW + 60 + 2 * HOUR).replace("Z", "+02:00")
    assert undone(me, {"booking": 1, "at": elsewhere}) == {"opened": 1}
    assert trades(db) == []


def test_a_booking_can_be_undone_for_80_days(
    me: TestClient, db: psycopg.Connection, clock: Clock
) -> None:
    play, cloth, leather = shopping()
    upload(me, play)
    booked(me, request(inbox(me), {cloth: BOOKED, leather: BOOKED}))
    done, oldest = last_booking(me), T0 + 12
    clock(oldest + 80 * DAY + 1)
    assert inbox(me)["bookings"] == []
    why = "this booking is too old to undo; delete its trades in the ledger"
    refused(me.post(UNDO, json=done), 400, why)
    assert len(trades(db)) == 2
    clock(oldest + 80 * DAY)
    assert undone(me, done) == {"opened": 2}
    assert trades(db) == []


def test_the_ledger_refuses_an_undo(me: TestClient, db: psycopg.Connection) -> None:
    play, cloth, _ = shopping()
    upload(me, play)
    booked(me, request(inbox(me), {cloth: BOOKED}))
    log_by_hand(me, trade(0, HOUR, "sell", 8, 2_000))
    before = tables(db)
    said = got(me.post(UNDO, json=last_booking(me)), "AddonRefusal", 400)
    assert said["error"] == "a trade logged by hand would lack 8 units"
    assert (said["trade"]["trade_id"], said["trade"]["side"]) == (2, "sell")
    assert tables(db) == before


def test_an_undo_after_which_a_sale_needs_the_goods_of_a_merchant(
    me: TestClient, db: psycopg.Connection
) -> None:
    """Their record is booked by that, under the number of the undone booking. Open again is only
    that of the purchase."""
    play = Play()
    play.open()
    bought = f"purchase:{play.buy(10, 2, 30, THREAD)}"
    play.close(20)
    play.shop(100, (THREAD, 5, 1, 10, 1))
    upload(me, play)
    booked(me, request(inbox(me), {bought: BOOKED}))
    log_by_hand(me, trade(0, 200, "sell", 2, 100, sku=THREAD))
    assert undone(me, last_booking(me)) == {"opened": 1}
    assert trades(db) == [("buy", THREAD, 5, 50, "addon"), ("sell", THREAD, 2, 100, "form")]
    listed = inbox(me)
    assert (keys(listed), listed["bookings"]) == ([bought], [])
    assert booked(me, request(listed, {bought: BOOKED})) == {"booking": 2, "entries": 1}


def test_entries_are_put_back(me: TestClient, db: psycopg.Connection) -> None:
    play, cloth, leather = shopping()
    upload(me, play)
    listed = inbox(me)
    booked(me, request(listed, {cloth: BOOKED, leather: LEFT}))
    refused(me.post(UNDO, json={"keys": [cloth]}), 404, "no such entry")  # it is booked
    assert me.delete("/api/trades/1").status_code == 200
    before = tables(db)
    refused(me.post(UNDO, json={"keys": [cloth, "purchase:nobody"]}), 404, "no such entry")
    assert tables(db) == before  # all of them or none
    assert undone(me, {"keys": [cloth, leather]}) == {"opened": 2}
    assert (inbox(me)["entries"], trades(db)) == (listed["entries"], [])
    refused(me.post(UNDO, json={"keys": [cloth]}), 404, "no such entry")


# --- a body that is none -----------------------------------------------------------------


@pytest.mark.parametrize(("method", "path"), [("POST", BOOK), ("POST", UNDO), ("PUT", WHO)])
def test_a_body_that_is_no_object(
    me: TestClient, db: psycopg.Connection, method: str, path: str
) -> None:
    upload(me, shopping()[0])
    before = tables(db)
    for raw, why in {
        b"": "body must be a JSON object",
        b"[]": "body must be a JSON object",
        b'"text"': "body must be a JSON object",
        b"null": "body must be a JSON object",
        b"{": "body must be a JSON object",
        b"\xff\xfe": "body must be a JSON object",
        b'{"rev": NaN}': "body must be a JSON object",
        b"[" * 9_999: "body must be a JSON object",
        b'{"keys": ["\\u0000"]}': "a text must not contain a NUL character",
        b'{"keys": ["\\ud800"]}': "a text is not valid Unicode",
    }.items():
        refused(me.request(method, path, content=raw), 400, why)
    large = me.request(method, path, content=b" " * (MAX_BODIES.get(path, MAX_BODY_BYTES) + 1))
    refused(large, 413, "request body too large")
    assert tables(db) == before


def test_a_body_that_asks_for_nothing_we_know(me: TestClient, db: psycopg.Connection) -> None:
    play, cloth, _ = shopping()
    upload(me, play)
    good = request(inbox(me), {cloth: BOOKED})
    before = tables(db)
    for body, why in (
        ({}, "the body lacks rev"),
        ({"rev": good["rev"]}, "the body lacks answers"),
        (good | {"answers": []}, "answers must be an object"),
        (good | {"answers": {cloth: []}}, "an answer must be an object"),
        (good | {"answers": {cloth: {"opp_id": None}}}, "an answer lacks do"),
        (good | {"answers": {cloth: {"do": "buy"}}}, "do must be one of: book, leave"),
        (good | {"costs": {"111": 5}}, 'costs must be named "<house_id>:<sku_id>"'),
        (good | {"wallet": 1}, "wallet must be true or false"),
        (good | {"user": 2}, "the body has a field that is not known"),
    ):
        refused(me.post(BOOK, json=body), 400, why)
        refused(me.post(f"{BOOK}?dry_run=true", json=body), 400, why)
    at = iso(NOW)
    undos: list[Any] = [
        {},
        {"booking": 1},
        {"at": at},
        {"booking": "1", "at": at},
        {"booking": True, "at": at},
        {"booking": 0, "at": at},
        {"booking": 2**63, "at": at},
        {"booking": 1, "at": NOW},
        {"booking": 1, "at": "yesterday"},
        {"booking": 1, "at": at, "keys": [cloth]},
        {"keys": cloth},
        {"keys": [1]},
        {"keys": [[]]},
    ]
    for body in undos:
        why = 'body must be {"booking": number, "at": its time} or {"keys": [...]}'
        refused(me.post(UNDO, json=body), 400, why)
    for body in ({}, {"include": None}, {"include": 1}, {"include": "true"}):
        refused(me.put(WHO, json=body), 400, "include must be true or false")
    assert tables(db) == before


# --- one at a time -----------------------------------------------------------------------


def waits(uid: int, path: str, gate: object = addon._working) -> None:
    """Returns when such a request of this user waits, for its turn if nothing else is said."""
    until(lambda: (uid, path) in places._queues[gate])


def at_once(calls: list[Callable[[], Any]]) -> list[Any]:
    """The answers to requests that as many threads send at the same moment."""
    start = threading.Barrier(len(calls))

    def send(call: Callable[[], Any]) -> Any:
        start.wait()
        return call()

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(send, calls))


def test_two_uploads_and_two_bookings_of_two_users_at_the_same_moment(
    me: TestClient, bob: TestClient, db: psycopg.Connection
) -> None:
    """Every record comes in once, and an entry is booked once or not at all: an upload that is
    faster changes the list. The same sent again waits for the first one."""
    days, new, sold = 5, Counter[int](), Counter[int]()
    for day in range(days):
        calls: list[Callable[[], Any]] = []
        for c, guid in ((me, ALDA), (bob, BERT)):
            first, cloth, _ = shopping(day * DAY, guid=guid)
            upload(c, first)
            body = request(inbox(c), {cloth: BOOKED})
            file = saved(first, shopping(day * DAY + HOUR, guid=guid)[0])
            calls += [partial(c.post, UPLOAD, content=file), partial(c.post, BOOK, json=body)] * 2
        came = at_once(calls)
        for uid, uploads, bookings in (
            (ME, came[0:4:2], came[1:4:2]),
            (BOB, came[4::2], came[5::2]),
        ):
            assert {r.status_code for r in uploads} <= {200, 503}
            assert {r.status_code for r in bookings} <= {200, 409, 503}
            new[uid] += sum(r.json()["new"] for r in uploads if r.status_code == 200)
            sold[uid] += sum(r.status_code == 200 for r in bookings)
            assert len(trades(db, uid)) == sold[uid] <= day + 1
    assert new == {ME: days * 10, BOB: days * 10}
    stored = Counter(row["user_id"] for row in tables(db)["addon_record"])
    assert stored == {ME: days * 22, BOB: days * 22}  # two sessions a day, each with its header


def test_one_booking_six_times_at_the_same_moment(me: TestClient, db: psycopg.Connection) -> None:
    play, cloth, leather = shopping()
    upload(me, play)
    body = request(inbox(me), {cloth: BOOKED, leather: BOOKED})
    came = Counter(r.status_code for r in at_once([partial(me.post, BOOK, json=body)] * 6))
    assert came[200] == 1 and set(came) <= {200, 409, 503}
    assert len(trades(db)) == 2


def test_who_waits_too_long(
    me: TestClient, db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload(me, shopping()[0])
    before = tables(db)
    monkeypatch.setattr(places, "WAIT", 0.1)
    with addon._working:
        for method, path in CALLS:
            r = me.request(method, path, json={})
            refused(r, 503, RUNNING)
            assert r.headers["Retry-After"] == "10"
    # Two uploads are in memory already. The other requests bring nothing of that size.
    with addon._bodies, addon._bodies:
        refused(me.post(UPLOAD, content=b""), 503, RUNNING)
        assert me.get(INBOX).status_code == 200
    # One of the user's own is in memory already.
    for path in MAX_BODIES:
        with places._own[ME, path]:
            refused(me.post(path, content=b""), 503, RUNNING)
    assert tables(db) == before


def test_who_came_first_goes_first(
    app: Any, me: TestClient, bob: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A newer request of the same user for the same thing has the place of the older one, which
    gets no turn any more."""
    calls = [(uid, *call) for call in CALLS for uid in (BOB, ME)]
    came = []

    def noted(request: Request) -> Iterator[Any]:
        came.append((user_id(request), request.method, request.url.path))
        yield from get_conn(request)

    monkeypatch.setitem(app.dependency_overrides, get_conn, noted)
    with ThreadPoolExecutor(len(calls) + 1) as pool, addon._working:
        sent = []
        for uid, method, path in calls:
            sent.append(pool.submit((me if uid == ME else bob).request, method, path, json={}))
            waits(uid, path)
        newer, older = pool.submit(me.get, INBOX), sent.pop(calls.index((ME, "GET", INBOX)))
        refused(older.result(10), 503, RUNNING)
        assert not any(r.done() for r in (*sent, newer))
    assert came == calls


def test_other_pages_answer_meanwhile(
    app: Any, me: TestClient, bob: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A list is being made and everything else that can wait does, without a connection of the
    pool. The user can still log a trade, for which the ledger must not be locked."""
    upload(me, shopping()[0])
    began, go_on = threading.Event(), threading.Event()

    def slow(source: Any) -> Any:
        began.set()
        assert go_on.wait(30)
        return real(source)

    real = addon.interpret  # type: ignore[attr-defined]
    monkeypatch.setattr("fah.api.addon.interpret", slow)
    with ThreadPoolExecutor(13) as pool:
        listed = pool.submit(me.get, INBOX)
        assert began.wait(10)
        try:
            waiting = [pool.submit(c.request, *call, json={}) for c in (me, bob) for call in CALLS]
            until(lambda: len(places._queues[addon._working]) == len(waiting))
            until(lambda: connections_in_use(app) == 1)
            log_by_hand(me, trade(0, HOUR, "buy", 5, 400, sku=LEATHER))
            for c in (me, bob):
                assert c.get("/api/positions").status_code == 200
        finally:
            go_on.set()
        assert len(got(listed.result(), "AddonInbox")["entries"]) == 2
        assert {r.result().status_code for r in waiting} <= {200, 400, 404}


def connections_in_use(app: Any) -> int:
    stats = app.state.pool.get_stats()
    return int(stats["pool_size"] - stats["pool_available"])


# --- a real server -----------------------------------------------------------------------


@pytest.fixture
def port(app: Any) -> Iterator[int]:
    config = uvicorn.Config(app, port=0, log_level="critical", timeout_graceful_shutdown=1)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run)
    thread.start()
    until(lambda: server.started)
    yield server.servers[0].sockets[0].getsockname()[1]
    server.should_exit = True
    thread.join()


def connect(
    port: int, c: TestClient, method: str, path: str, body: bytes = b"", kept: int = 0
) -> socket.socket:
    """The connection of a request of this user. The last `kept` bytes of its body do not come."""
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4_096)
    s.settimeout(30)
    s.connect(("127.0.0.1", port))
    head = [f"{method} {path} HTTP/1.1", "Host: x", "X-Requested-With: fah"]
    head.append("Cookie: " + "; ".join(f"{name}={value}" for name, value in c.cookies.items()))
    head.append(f"Content-Length: {len(body)}\r\n\r\n")
    s.sendall("\r\n".join(head).encode() + body[: len(body) - kept])
    return s


def answered(s: socket.socket) -> int:
    """Reads the whole answer and returns its status."""
    with s, HTTPResponse(s) as r:
        r.begin()
        r.read()
        return r.status


def full() -> bool:
    """Whether two uploads are in memory."""
    return addon._bodies._value == 0


def test_clients_that_send_slowly_and_go_away(
    port: int, me: TestClient, bob: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """None of them has a turn, so all else goes on. Two of them have the places for an upload,
    until they are gone."""
    monkeypatch.setattr(places, "WAIT", 1)
    file = saved(shopping()[0])
    slow = [connect(port, c, "POST", UPLOAD, file, kept=100) for c in (me, bob)]
    until(full)
    slow += [
        connect(port, me, method, path, b"{}", kept=1)
        for method, path in (("POST", BOOK), ("POST", UNDO), ("PUT", WHO))
    ]
    assert answered(connect(port, me, "POST", UPLOAD, file)) == 503
    assert answered(connect(port, me, "GET", INBOX)) == 200
    for s in slow:
        s.close()
    until(lambda: not full())
    assert answered(connect(port, me, "POST", UPLOAD, file)) == 200
    assert len(inbox(me)["entries"]) == 2


def test_an_upload_that_does_not_arrive_replaces_none(port: int, me: TestClient) -> None:
    """The older one is here and waits for its turn. Otherwise the user would have neither."""
    file = saved(shopping()[0])
    with addon._working:
        older = connect(port, me, "POST", UPLOAD, file)
        waits(ME, UPLOAD)
        newer = connect(port, me, "POST", UPLOAD, file, kept=1)
        waits(ME, UPLOAD, places._own[ME, UPLOAD])
        time.sleep(0.2)  # the older one looks around again
    assert answered(older) == 200
    newer.close()


def test_a_user_has_one_place_for_uploads(port: int, me: TestClient, bob: TestClient) -> None:
    """Two files that never arrive would keep everybody else out."""
    file = saved(shopping()[0])
    first = connect(port, bob, "POST", UPLOAD, file, kept=1)
    until(lambda: addon._bodies._value == 1)
    second = connect(port, bob, "POST", UPLOAD, file, kept=1)
    waits(BOB, UPLOAD, places._own[BOB, UPLOAD])
    assert answered(connect(port, me, "POST", UPLOAD, file)) == 200
    for s in (first, second):
        s.sendall(file[-1:])
        assert answered(s) == 200


@pytest.mark.parametrize(("path", "other"), [(BOOK, CSV), (CSV, BOOK)])
def test_a_user_has_one_place_for_a_large_body(
    port: int, me: TestClient, bob: TestClient, path: str, other: str
) -> None:
    """The second one waits outside, where nobody reads it. Everybody else goes on, and the same
    user elsewhere. The first one goes away, as when its page is loaded anew."""
    place = places._own[BOB, path]
    first = connect(port, bob, "POST", path, b"{}", kept=1)
    until(place.locked)
    second = connect(port, bob, "POST", path, b"{}", kept=1)
    waits(BOB, path, place)
    for c, goes_on in ((me, path), (bob, other), (bob, UPLOAD)):
        assert answered(connect(port, c, "POST", goes_on, b"{}")) == 400  # there is nothing in it
    waits(BOB, path, place)
    first.close()
    until(lambda: not places._queues[place])
    second.sendall(b"}")
    assert answered(second) == 400


@pytest.mark.parametrize("path", MAX_BODIES)
def test_nobody_reads_the_body_of_another_method(port: int, me: TestClient, path: str) -> None:
    """The answer is there before the end of the body. "import" is no `{trade_id}`."""
    for method in ("PUT", "PATCH", "DELETE"):
        assert answered(connect(port, me, method, path, b"{}", kept=1)) == 404


def test_clients_that_do_not_read_their_answer(
    port: int, me: TestClient, bob: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """They hold neither the turn nor a place for an upload nor one of the pool's connections:
    the next one gets its answer all the same."""
    monkeypatch.setattr(places, "WAIT", 1)
    long = {"rev": "a" * 8_000_000}  # more than the buffers between the two take
    monkeypatch.setattr(answers, "page", lambda *_, **__: long)
    monkeypatch.setattr("fah.api.addon.asdict", lambda _: long)
    file = saved(shopping()[0])
    deaf = []
    for c in (me, bob, me):
        for call in (("GET", INBOX), ("POST", UPLOAD, file)):
            deaf.append(connect(port, c, *call))
            assert deaf[-1].recv(12) == b"HTTP/1.1 200"
    for s in deaf:
        s.close()
