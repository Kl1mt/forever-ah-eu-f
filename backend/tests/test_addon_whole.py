"""P18: two evenings with the real addon, from its saved file to the ledger (spec 13).

`tests/addon/test_import_recorder.py` proves in memory that the import understands what the addon
writes. Here the file goes the way of the user: upload, list, dry run, booking and undo through
the API with a database, and `fah addon-check` beside it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from fah import cli
from fah.addon.model import DAY
from tests import conftest
from tests.addon.records import AGILITY, BERT, CLOTH, LEATHER, SWORD, T0, THREAD, TUNIC
from tests.addon.test_import_recorder import added_up
from tests.addon.trader import SEW_BAG, SEW_BOLT, Entry, Trader
from tests.test_api_addon_import import (  # noqa: F401 - the fixtures: the server and the admin
    BOOKED,
    UPLOAD,
    Clock,
    app,
    booked,
    clients,
    clock,
    db,
    got,
    inbox,
    last_booking,
    me,
    preview,
    request,
    undone,
)

pytestmark = pytest.mark.db

leather, sword, tunic = (LEATHER, ""), (SWORD, ""), (TUNIC, AGILITY)
ALDA_PLAYS = {"name": "Testalda Beispiel", "faction": "Alliance", "result": "accepted"}
BERT_PLAYS = ALDA_PLAYS | {"name": "Testbert Beispiel"}


def first_evening(t: Trader) -> None:
    """Bought, sewn, sold to a merchant, and put up for a day."""
    t.open()
    t.buy(LEATHER, 100, 10_000)
    t.buy(CLOTH, 12, 240)
    t.bid(tunic, 4_000, 4_000)
    t.bid(sword, 3_000, 3_000)  # a merchant pays more for it
    t.close()
    t.mail()
    t.craft(SEW_BOLT, 1, 1, 1)
    t.shop()
    t.sell_to_merchant(leather, 10)
    t.sell_to_merchant(sword, 1)
    t.buy_thread(1)
    t.leave_shop()
    t.open()
    t.post(leather, 40, 300)
    t.post(tunic, 1, 9_000)
    t.close()
    t.logout()


def second_evening(t: Trader) -> None:
    """In the night 25 leather and the tunic were sold, and 15 leather came back. The bolts become
    a bag, and another character buys more than one letter can hold."""
    hides, robe = t.auctions
    t.sell((hides, 25))
    t.sell((robe, 1))
    t.wait(DAY)
    t.login()
    t.mail()
    t.craft(SEW_BAG, 1)
    t.logout()
    t.login(BERT)
    t.open()
    t.buy(CLOTH, 400, 9_000)
    t.close()
    t.wait(5)
    t.mail()
    t.logout()


def upload(c: TestClient, t: Trader) -> Any:
    [file] = t.files
    return got(c.post(UPLOAD, content=file), "AddonUpload")


def all_of(listed: Any, **more: Any) -> Any:
    """The request that books the whole list."""
    return request(listed, {entry["key"]: BOOKED for entry in listed["entries"]}, **more)


def ledger(db: psycopg.Connection) -> list[Entry]:  # noqa: F811
    """The rows in their order. Those of one second have none: a booking can write the rows of a
    merchant again, with new numbers."""
    return db.execute(
        "SELECT side, house_id, sku_id, qty, total, cut FROM trade ORDER BY ts, side, sku_id"
    ).fetchall()


def test_two_evenings(me: TestClient, db: psycopg.Connection, clock: Clock) -> None:  # noqa: F811
    t = Trader()
    first_evening(t)
    clock(T0 + t.now)
    assert upload(me, t) == {
        "parts": 1,
        "damaged": 0,
        "new": 45,
        "known": 0,
        "changed": 0,
        "too_old": 0,
        "skipped": {},
        "left_over": 0,
        "versions": [t.game.version],
        "characters": [ALDA_PLAYS],
    }
    listed = inbox(me)
    kinds = [entry["kind"] for entry in listed["entries"]]
    assert kinds == [*["purchase"] * 4, "craft", "merchant", "merchant"]
    assert listed["version"] == {"yours": t.game.version, "offered": t.game.version}
    body = all_of(listed)
    said = preview(me, body)
    assert ledger(db) == []
    assert booked(me, body) == {"booking": 1, "entries": 7}
    first = ledger(db)
    names = ("side", "house_id", "sku_id", "qty", "total")
    rows = [tuple(row[name] for name in names) for row in said["rows"]]
    assert sorted(rows) == sorted(row[:5] for row in first)
    assert added_up(first) == added_up(t.rows)
    after = inbox(me)
    assert (after["entries"], after["stock_equal"], after["gold"]["copper"]) == ([], 4, t.gold)
    # What a merchant sold counts from the first craft that needs it.
    assert after["stock"] == [{"sku_id": THREAD, "ledger": 0, "game": 5}]

    again = upload(me, t)
    assert (again["new"], again["known"]) == (0, 45)
    assert inbox(me) == after

    second_evening(t)
    clock(T0 + t.now)
    answer = upload(me, t)
    assert (answer["new"], answer["known"]) == (22, 45)
    assert answer["characters"] == [ALDA_PLAYS, BERT_PLAYS]
    listed = inbox(me)
    kinds = [entry["kind"] for entry in listed["entries"]]
    assert kinds == ["sale", "sale", "lost", "craft", "purchase"]
    assert booked(me, all_of(listed, wallet=True)) == {"booking": 2, "entries": 5}
    both = ledger(db)
    assert added_up(both) == added_up(t.rows)
    after = inbox(me)
    assert [after[name] for name in ("entries", "stock", "not_booked", "missing")] == [[]] * 4
    assert after["stock_equal"] == 4  # cloth, leather, thread and the bag
    assert db.execute("SELECT copper FROM wallet_log").fetchall() == [(t.gold,)]

    # Records: a craft, the letters of two sales and of what came back, the live purchase with its
    # two letters, and what the merchant sold for the craft.
    assert undone(me, last_booking(me)) == {"opened": 8}
    assert ledger(db) == first
    listed_again = inbox(me)
    assert listed_again["entries"] == listed["entries"]
    booked(me, all_of(listed_again))
    assert ledger(db) == both


def test_the_command_says_the_same_of_the_file_and_of_the_server(
    me: TestClient,  # noqa: F811
    clock: Clock,  # noqa: F811
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    t = Trader()
    first_evening(t)
    second_evening(t)
    monkeypatch.setattr("fah.cli.time.time", lambda: float(T0 + t.now))

    def check(*args: str) -> list[str]:
        assert cli.main(["addon-check", *args]) == 0
        return capsys.readouterr().out.splitlines()

    [content] = t.files
    file = tmp_path / "ForeverAHTrader.lua"
    file.write_bytes(content)
    of_file = check("--file", str(file))
    listed = of_file[of_file.index("all times are UTC") + 1 :]
    assert listed[:-19] == [
        "purchases: 5",
        "  2026-12-28 18:00:08  character 1: 100 x Leather (item 2), 1g, Alliance,"
        " live and in letters",
        "  2026-12-28 18:00:10  character 1: 12 x Cloth (item 1), 2s 40c, Alliance,"
        " live and in letters",
        "  2026-12-28 18:00:11  character 1: 1 x Tunic of Agility (item 9809), 40s, Alliance,"
        " live and in letters",
        "  2026-12-28 18:00:12  character 1: 1 x Sword (item 91), 30s, Alliance,"
        " live and in letters",
        "  2026-12-29 18:00:59  character 2: 400 x Cloth (item 1), 90s, Alliance,"
        " live and in letters",
        "postings: 2",
        "  2026-12-28 18:00:39  character 1: 40 x Leather (item 2), at 3s, Alliance, 24 h,"
        " deposit 19s 20c, expired",
        "  2026-12-28 18:00:40  character 1: 1 x Tunic of Agility (item 9809), at 90s,"
        " Alliance, 24 h, deposit 7s 20c, sold",
        "sales: 2",
        "  2026-12-28 19:00:40  character 1: 25 x Leather (item 2), 75s, Alliance, cut 3s 75c",
        "  2026-12-28 19:00:41  character 1: 1 x Tunic of Agility (item 9809), 90s, Alliance,"
        " cut 4s 50c",
        "lost deposits: 1",
        "  2026-12-29 18:00:39  character 1: 15 x Leather (item 2), 7s 20c, Alliance",
    ]
    merchants = "prices of merchants against the item data"
    counted = [
        "characters: 2; others, whose records do not count here: 0",
        "purchases: 5 live and in letters",
        "posts: 2 with all ids",
        "  of several pieces: none",
        "  ids: 2, without a post: 0, up to 10 s after the window had closed: 0",
        "own auctions, 24 h: 1 expired, 1 sold",
        "cancellations: none",
        "houses of visits: 3 Alliance",
        "houses of letters: 9 by the sender",
        "senders of invoices that are none of the houses: none",
        "sessions: 3 with an end, 0 without",
        f"{merchants}: nothing to compare; without a price there: 2",
        "errors, at most 20 a session: 0",
        "deposits against the formula: nothing to compare",
        "deposits not compared with the formula: 2 vendor price not known",
        "posts of several pieces, each of them rounded by itself: nothing to compare",
        "deposit of 1,000 Linen Cloth, Alliance: 2 h 6s 50c, 8 h 26s, 24 h 78s; not compared;"
        " visits: 3",
        "gold paid at each visit, purse against records: 3 equal, 0 different",
        "  not compared: none",
    ]
    assert listed[-19:] == counted

    clock(T0 + t.now)
    upload(me, t)
    monkeypatch.setenv("DATABASE_URL", conftest.require_db_url())
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr("os.nice", lambda _: 0)  # it would last until the end of the tests
    counted[11] = f"{merchants}: 1 equal, 0 different; without a price there: 1"  # the sword
    records, *of_server = check()
    assert records.startswith(of_file[1].split(";")[0] + ", 2026-12-28 18:00:0")
    assert records.endswith(" UTC; missing: 0")
    assert of_server == [
        *counted,
        "own auctions in the snapshots: nothing to compare",
        "bonus ids of own auctions: nothing to compare",
        "own auctions not looked for in the snapshots: 2 without two snapshots of that time",
        "time from the snapshot of the plan to the purchase: too few purchases (0)",
        "time from the newest snapshot to any other purchase: too few purchases (0)",
        "  not compared: 5 house or snapshot not known",
    ]
    booked(me, all_of(inbox(me)))
    assert check() == [records, *of_server]  # it does not ask what was booked
