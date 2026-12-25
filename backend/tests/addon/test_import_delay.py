"""P18: how old the snapshot was when the user bought (spec 13 section 7, "Report")."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

import psycopg
import pytest

from fah.addon import delay, store
from fah.addon.booking import book, defaults, review
from fah.addon.interpret import interpret
from fah.addon.model import DAY
from fah.db.migrate import migrate
from tests.addon.records import (
    ALDA,
    BAG,
    CATALOGUE,
    CLOTH,
    HOUR,
    LEATHER,
    NOW,
    ORK,
    T0,
    Play,
    World,
    parts,
)

COMMODITIES = (111, "commodities")
NONE = "0 purchases, too few"


def told(
    snapshots: Mapping[tuple[int, str], Sequence[tuple[int, int]]],
    *plays: Play,
    plans: Mapping[str, int] | None = None,
) -> tuple[str, str, int]:
    """What is said about purchases with a plan and about the others, and how many are left out.
    Of a snapshot: when the tool had it, and its own time, both after `T0`."""
    source = World(*plays).source()
    seen = delay.Seen(
        {record: T0 + t for record, t in (plans or {}).items()},
        {stream: [(T0 + had, T0 + t) for had, t in rows] for stream, rows in snapshots.items()},
    )
    by_plan, by_snapshot, left_out = delay.lines(source, interpret(source), seen)
    assert left_out.endswith(" purchases, house or snapshot not known")
    return (
        by_plan.removeprefix("time from the snapshot of the plan to the purchase: "),
        by_snapshot.removeprefix("time from the newest snapshot to a purchase without a plan: "),
        int(left_out.split()[2]),
    )


def buys(
    *minutes: int, item: int = CLOTH, guid: str = ALDA, **place: Any
) -> tuple[Play, list[str]]:
    """A visit with a purchase after each of these minutes, and their records. The answer comes
    two seconds after the click."""
    play = Play(0, guid)
    play.open(0, **place)
    return play, [play.buy(60 * m - 2, 1 + n, 100, item) for n, m in enumerate(minutes)]


def test_minutes_from_the_newest_snapshot_that_the_tool_had() -> None:
    """One that was made before the purchase and came after it, the user has not seen."""
    play, _ = buys(10, 20, 30, 40, 61, 70)
    rows = [(120, 60), (3_690, 3_600), (-3_000, -3_540)]
    assert told({COMMODITIES: rows}, play) == (
        NONE,
        "6 purchases, a quarter within 12 min, half within 24 min, three quarters within 36 min,"
        " the longest 60 min",
        0,
    )


@pytest.mark.parametrize(("had", "longest"), [(14 * 60, 3), (14 * 60 + 1, 14)])
def test_a_snapshot_counts_from_the_second_in_which_it_came(had: int, longest: int) -> None:
    play, _ = buys(*[14] * 5)
    _, line, _ = told({COMMODITIES: [(0, 0), (had, 11 * 60)]}, play)
    assert line.endswith(f"the longest {longest} min")


def test_under_five_purchases_nothing_is_said() -> None:
    play, _ = buys(10, 20, 30, 40)
    assert told({COMMODITIES: [(0, 0)]}, play) == (NONE, "4 purchases, too few", 0)


def test_a_purchase_with_a_plan_counts_from_the_snapshot_of_the_plan() -> None:
    """Also when only its letter is linked. One that was made after the purchase is not what the
    user bought by."""
    play, records = buys(10, 20, 30, 40, 50, 55, item=LEATHER)
    letter = play.won(DAY, 40 * 60, 4, 100, LEATHER)
    plans = dict.fromkeys([*records[:3], letter, records[4]], -300) | {records[5]: 56 * 60}
    assert told({COMMODITIES: [(60, 0)]}, play, plans=plans) == (
        "5 purchases, a quarter within 25 min, half within 35 min, three quarters within 45 min,"
        " the longest 55 min",
        "1 purchases, too few",
        0,
    )


def test_letters_alone_do_not_say_when_and_a_craft_is_no_purchase() -> None:
    play = Play()
    play.recipe(10, 100, BAG, 1, [(CLOTH, 6)])
    play.cast(20, 100, 1)
    sender: dict[str, Any] = {"from": "Alliance Auction House"}
    play.won(DAY, HOUR, 5, 500, **sender)
    assert told({COMMODITIES: [(0, 0)]}, play) == (NONE, NONE, 0)


@pytest.mark.parametrize(
    ("stream", "what"),
    [
        ((111, "commodities"), {}),
        ((111, "auctions"), {"item": BAG}),
        ((114, "commodities"), {"guid": ORK}),
        ((117, "commodities"), {"npc": 15677, "maps": (1434, 1415)}),
    ],
)
def test_the_snapshot_is_that_of_the_house_and_the_kind_of_goods(
    stream: tuple[int, str], what: Any
) -> None:
    play, _ = buys(10, **what)
    streams = [(h, kind) for h in (111, 114, 117) for kind in ("auctions", "commodities")]
    rows = {other: [(0, 0)] for other in streams}
    assert told({stream: rows.pop(stream)}, play) == (NONE, "1 purchases, too few", 0)
    assert told(rows, play) == (NONE, NONE, 1)


def test_what_cannot_be_compared_is_counted() -> None:
    nowhere, _ = buys(10, npc=1, maps=None)
    assert told({COMMODITIES: [(0, 0)]}, nowhere) == (NONE, NONE, 1)
    play, _ = buys(10)
    assert told({COMMODITIES: [(601, 0)]}, play) == (NONE, NONE, 1)


# --- from the database ---------------------------------------------------------------------


def _at(t: int) -> datetime:
    return datetime.fromtimestamp(T0 + t, UTC)


@pytest.mark.db
def test_plans_and_snapshots_of_the_database(db: psycopg.Connection) -> None:
    """A replay writes a new `processed_at`, and a snapshot from the archive has no time at which
    it was fetched. One that no page has shown yet does not count."""
    migrate(db)
    for (item, bonus), sku in CATALOGUE.skus.items():
        db.execute(
            "INSERT INTO item (item_id, name, is_commodity) VALUES (%s, 'x', %s)"
            " ON CONFLICT DO NOTHING",
            (item, item in CATALOGUE.commodities),
        )
        db.execute(
            "INSERT INTO sku (sku_id, item_id, bonus_key) VALUES (%s, %s, %s)", (sku, item, bonus)
        )
    for house, kind, t, fetched, processed in (
        (111, "commodities", 0, 60, 3 * DAY),
        (111, "commodities", 600, None, 700),
        (111, "commodities", 1_200, 1_230, None),
        (117, "auctions", 0, 5, 7),
        (111, "commodities", -100 * DAY, -100 * DAY, -100 * DAY),
    ):
        times = [None if x is None else _at(x) for x in (t, fetched, processed)]
        db.execute(
            "INSERT INTO snapshot (house_id, kind, ts, fetched_at, processed_at)"
            " VALUES (%s, %s, %s, %s, %s)",
            (house, kind, *times),
        )
    play, records = buys(10, 20)
    with db.transaction():
        store.save(db, 1, parts(play), NOW)
        source = store.load(db, 1, NOW)
        opened = review(source, interpret(source))
        store.apply(db, 1, source, book(opened, defaults(opened.found)))
        rows = db.execute("SELECT record_id, trade_id FROM addon_trade").fetchall()
        trades: dict[str, int] = dict(rows)
        for record, snapshot_ts in zip(records, (_at(-300), None), strict=True):
            db.execute(
                "INSERT INTO trade_advice (trade_id, user_id, opp_id, strategy, snapshot_ts, qty,"
                " buy_cost, exp_profit, cons_profit) VALUES (%s, 1, 1, 'flip', %s, 1, 1, 1, 1)",
                (trades[record], snapshot_ts),
            )
        seen = delay.load(db, 1, source)
        assert not delay.load(db, 2, source).plans
    assert seen.plans == {records[0]: T0 - 300}
    assert {stream: sorted(rows) for stream, rows in seen.snapshots.items()} == {
        (111, "commodities"): [(T0 + 60, T0), (T0 + 700, T0 + 600)],
        (117, "auctions"): [(T0 + 5, T0)],
    }
