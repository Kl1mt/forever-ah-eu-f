"""P18: the import against evenings of which the truth is known (spec 13 section 11)."""

from __future__ import annotations

import copy
import itertools
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import fields, replace
from datetime import timedelta
from typing import Any, get_args

import psycopg
import pytest
from psycopg.types.json import Jsonb

from fah.addon import store
from fah.addon.chunks import KINDS, read_parts
from fah.addon.model import Answer, LedgerChange, Opened, Source
from fah.db.migrate import migrate
from fah.ledger.core import Trade
from tests import conftest
from tests.addon import truth
from tests.addon.evenings import (
    CHECKS,
    FEW,
    SETS,
    Careful,
    Chooser,
    Player,
    Tool,
    differences,
    exact,
)
from tests.addon.truth import CLOTH, ITEMS

ME = 1


@pytest.mark.parametrize("seed", range(1, 13), ids="seed-{}".format)
@pytest.mark.parametrize("number", [1, 2, 3, 4, 5, 6, 7, 9, 10], ids="set-{}".format)
def test_the_ledger_is_the_true_one(number: int, seed: int) -> None:
    assert exact(seed, SETS[number]) == []


@pytest.mark.parametrize("seed", [1, 2, 3], ids="seed-{}".format)
@pytest.mark.parametrize(
    ("check", "number"), [("chosen", 8), ("edited", 1), ("undone", 8), ("in_one_go", 8)]
)
def test_whatever_the_user_does(check: str, number: int, seed: int) -> None:
    assert CHECKS[check](seed, SETS[number]) == []


# --- the same with the database -----------------------------------------------------------


class Twin(Tool):
    """Does everything a second time in the tables, and works on what these hold."""

    def __init__(self, conn: psycopg.Connection) -> None:
        super().__init__()
        self.conn = conn
        self.behind = 0  # uploads whose newest records did not fit

    def upload(self, data: bytes, now: int) -> int:
        world = self.world
        before = set(world.records)
        super().upload(data, now)
        # `World` takes everything: what is later than the oldest MAX_NEW records goes out again.
        new = {r.place: r for i, (_, r) in world.records.items() if i not in before}
        places = sorted(place for place, r in new.items() if r.kind != "session")
        late = places[store.MAX_NEW :]
        for place, r in new.items():
            if late and place > places[store.MAX_NEW - 1]:
                del world.records[r.id]
                if r.kind == "session":
                    del world.sessions[r.db, r.session]
        with self.conn.transaction():
            saved = store.save(self.conn, ME, read_parts(data, now), now)
        assert (saved.new, saved.left_over) == (len(places) - len(late), len(late))
        assert (saved.changed, saved.damaged) == (0, 0)
        self.behind += self.source(now).behind and bool(late)
        return saved.left_over

    def write(self, change: LedgerChange, now: int, number: int | None = None) -> int:
        with self.conn.transaction():
            booked = store.apply(self.conn, ME, self.world.source(now), change, number=number)
        out = super().write(change, now, number)
        self.source(now)
        assert booked in (None, out)
        return out

    def source(self, now: int) -> Source:
        with self.conn.transaction():
            have = store.load(self.conn, ME, now)
        want = super().source(now)
        told = {guid: [r for r in rs if r.kind != "gold"] for guid, rs in want.records.items()}
        links = sorted(want.links, key=lambda k: (k.trade_id, k.record_id))
        want = replace(want, records={g: rs for g, rs in told.items() if rs}, links=links)
        for name in {f.name for f in fields(Source)} - {"catalogue"}:  # it holds the named goods
            assert getattr(have, name) == getattr(want, name), name
        return have


@pytest.fixture(scope="module")
def tables() -> Iterator[psycopg.Connection]:
    with psycopg.connect(conftest.require_db_url(), autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        migrate(conn)
        conn.execute(
            "INSERT INTO user_setting (user_id, key, value) VALUES (%s, 'trade_blackwater', %s)",
            (ME, Jsonb(True)),
        )
        for item in {i.id: i for i in ITEMS}.values():
            name = item.name.partition(" of ")[0]
            conn.execute(
                "INSERT INTO item (item_id, name, is_commodity, vendor_sell, name_i18n)"
                " VALUES (%s, %s, %s, %s, '{}')",
                (item.id, name, item.commodity, item.sells),
            )
            if item.price:
                conn.execute("INSERT INTO vendor_item VALUES (%s, %s)", (item.id, item.price))
        for item in ITEMS:
            suffix = item.name.partition(" of ")[2]
            conn.execute(
                "INSERT INTO sku (sku_id, item_id, bonus_key, suffix_name) VALUES (%s, %s, %s, %s)",
                (item.sku, item.id, item.bonus, f"of {suffix}" if suffix else None),
            )
        yield conn


@pytest.fixture
def db(tables: psycopg.Connection) -> Iterator[psycopg.Connection]:
    """What a test writes is gone after it, and ids begin at 1, as those of `World`."""
    with tables.transaction(force_rollback=True):
        for ids in ("trade_trade_id_seq", "trade_batch_seq"):
            tables.execute("SELECT setval(%s, 1, false)", (ids,))
        yield tables


@pytest.mark.db
@pytest.mark.parametrize(("number", "seed"), [(5, 3), (8, 2)])
def test_the_tables_hold_what_the_rules_say(db: psycopg.Connection, number: int, seed: int) -> None:
    player = Player(seed, SETS[number], Twin(db))
    player.play()
    assert differences(player) == []


@pytest.mark.db
def test_a_file_that_is_too_large_is_taken_in_several_uploads(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store, "MAX_NEW", 60)
    tool = Twin(db)
    player = Player(8, SETS[4], tool)
    player.play()
    assert differences(player) == []
    assert tool.behind


# --- do they notice anything? ------------------------------------------------------------


@pytest.fixture(scope="module")
def evening() -> Player:
    """One with everything, and nothing is wrong."""
    player = Player(9, SETS[8])
    player.play()
    assert differences(player) == []
    return player


def spoiled(evening: Player, *others: Trade, without: int | None = None) -> list[str]:
    """`differences` when some trades of the ledger are others, or one was never booked."""
    player = copy.copy(evening)
    player.tool = copy.copy(evening.tool)
    player.tool.world = world = copy.copy(evening.tool.world)
    trades = world.trades | {t.trade_id: t for t in others}
    world.trades = {i: t for i, t in trades.items() if i != without}
    open_again = {k.record_id for k in world.links if k.trade_id == without}
    world.links = [k for k in world.links if k.trade_id != without]
    world.decisions = {r: d for r, d in world.decisions.items() if r not in open_again}
    return differences(player)


def booked(evening: Player, side: str) -> list[Trade]:
    """The trades of the addon."""
    trades = evening.tool.world.trades.values()
    return [t for t in trades if t.side == side and t.source == "addon"]


@pytest.mark.parametrize(
    ("side", "changes", "said"),
    [
        ("buy", {"total": 1}, "buy "),
        ("sell", {"cut": -1}, "sell "),
        ("deposit_lost", {"total": FEW + 1}, "deposit_lost "),
        ("deposit_lost", {"house_id": 1}, "deposit_lost "),
        ("craft_out", {"qty": 1}, "craft_out "),
        ("buy", {"ts": timedelta(minutes=2)}, "is not of the time of"),
        ("sell", {"ts": timedelta(seconds=2)}, "is not of the time of"),
    ],
)
def test_a_wrong_trade_is_noticed(
    evening: Player, side: str, changes: Mapping[str, Any], said: str
) -> None:
    t = booked(evening, side)[0]
    other = replace(t, **{name: getattr(t, name) + more for name, more in changes.items()})
    assert any(said in line for line in spoiled(evening, other))


def test_two_trades_with_the_numbers_of_each_other_are_noticed(evening: Player) -> None:
    """No sum tells of them."""
    pairs = itertools.combinations(booked(evening, "deposit_lost"), 2)
    a, b = next(
        (a, b)
        for a, b in pairs
        if (a.sku_id, a.house_id) == (b.sku_id, b.house_id) and a.total != b.total
    )
    lines = spoiled(evening, replace(b, trade_id=a.trade_id), replace(a, trade_id=b.trade_id))
    assert len(lines) == 4
    assert all("stands for" in line or "is not of the time of" in line for line in lines)


def test_a_trade_that_is_missing_is_noticed(evening: Player) -> None:
    lines = spoiled(evening, without=booked(evening, "deposit_lost")[0].trade_id)
    assert any("is not in the ledger" in line for line in lines)
    assert any("is proposed again" in line for line in lines)


def test_other_goods_and_gold_than_the_addon_saw_are_noticed(
    evening: Player, monkeypatch: pytest.MonkeyPatch
) -> None:
    char, auction = evening.realm.chars[0], evening.realm.auctions[0]
    monkeypatch.setitem(char.bags, CLOTH, char.bags[CLOTH] + 1)
    monkeypatch.setattr(char, "gold", char.gold + 1)
    monkeypatch.setattr(auction, "deposit", auction.deposit + FEW + 1)
    monkeypatch.setattr(evening.tool, "problems", [])
    evening.save(final=True)
    assert [x.split()[0] for x in evening.tool.problems] == ["stock", "gold", "deposits"]
    assert any("after the stock count" in x and "Cloth" in x for x in differences(evening))


class Forgetful(Careful):
    """Its undo leaves everything as it is, and the first row of a booking gets no links."""

    def undo(self, number: int, now: int) -> None:
        pass

    def write(self, change: LedgerChange, now: int, number: int | None = None) -> int:
        some = [replace(new, ties=()) for new in change.rows[:1]]
        return super().write(replace(change, rows=some + change.rows[1:]), now, number)


def test_a_booking_that_forgets_something_is_noticed() -> None:
    tool = Forgetful()
    Player(1, SETS[1], tool).play()
    assert any("is booked, but not linked" in x for x in tool.problems)
    assert any("does not give back what was" in x for x in tool.problems)


# --- are the evenings as rich as they should be? ------------------------------------------


def test_the_evenings_have_everything_that_the_addon_writes() -> None:
    records, events = list[dict[str, Any]](), set[str]()
    for number, seed in (1, 1), (4, 2):
        player = Player(seed, SETS[number])
        player.play()
        records += [r for pc in player.pcs for r in pc.records]
        events |= {e.kind for e in player.realm.events}
    assert events == set(get_args(truth.Kind))
    kinds = {r["k"] for r in records}
    assert KINDS.keys() - kinds == {"quote_no", "refused", "gold", "error"}  # tested elsewhere
    assert kinds <= KINDS.keys()
    letters = {r["what"] for r in records if r["k"] == "letter"}
    assert letters == {"sold", "won", "expired", "cancelled", "outbid"}
    assert {r["cost"] > 0 for r in records if r["k"] == "cancel"} == {False, True}
    pairs = {(a["k"], b["k"]) for a, b in itertools.pairwise(records)}
    assert ("close", "post_ok") in pairs  # the window was closed before the answer came


class Listener(Tool):
    """Knows how often which answer was given."""

    def __init__(self) -> None:
        super().__init__()
        self.said: Counter[str] = Counter()

    def book(self, opened: Opened, answers: Mapping[str, Answer], now: int) -> int | None:
        self.said.update(answer.hand or answer.do for answer in answers.values())
        self.said["later"] += len(opened.found.proposals) - len(answers)
        return super().book(opened, answers, now)

    def write(self, change: LedgerChange, now: int, number: int | None = None) -> int:
        self.said["put back"] += None in change.decisions.values()
        return super().write(change, now, number)


def test_a_chooser_makes_every_choice() -> None:
    tool = Listener()
    Chooser(1, SETS[8], tool).play()
    assert tool.said.keys() == {"book", "mine", "take", "both", "leave", "later", "put back"}
    assert all(tool.said.values())
