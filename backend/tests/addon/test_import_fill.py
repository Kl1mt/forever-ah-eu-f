"""P18: the units that a booking lacks (spec 13 sections 3.7 and 3.8)."""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from fah.addon import fill as module
from fah.addon.fill import Draft, Goods, fill, part
from fah.addon.model import DAY, LedgerChange, Link, NewRow, Row, ShopBuy, Tie
from fah.ledger import core
from fah.ledger.core import LedgerError, Trade
from tests.addon.records import ALDA, CLOTH, LEATHER, NOW, ORK, T0, THREAD, Play, World, trade

THEN = datetime.fromtimestamp(T0, UTC)  # when an earlier booking was made


def new(
    name: str,
    t: int,
    side: str,
    qty: int,
    total: int = 0,
    *,
    house: int | None = 111,
    sku: int = CLOTH,
    home: int = 111,
    avoid: Collection[int] = (),
) -> Draft:
    """A row of the entry `name`, which rests on the record `name`."""
    row = Row(T0 + t, house, sku, side, qty, total)
    return Draft(row, name, (Tie(name),), home, frozenset(avoid))


def merchant(name: str, t: int, qty: int, price: int = 25, **fields: Any) -> Draft:
    """A sale to a merchant, which has no house yet."""
    return new(name, t, "vendor_sell", qty, qty * price, house=None, **fields)


def bought(
    name: str, t: int, units: int, total: int, *, sku: int = THREAD, home: int = 111
) -> Goods:
    """A purchase at a merchant that nothing uses yet."""
    return ShopBuy(name, home, T0 + t, sku, units, total), None


def filled(
    world: World,
    *drafts: Draft,
    goods: Iterable[Goods] = (),
    costs: Mapping[tuple[int, int], int] | None = None,
    change: LedgerChange | None = None,
    links: Mapping[int, str] | None = None,
    now: int = NOW,
) -> list[NewRow]:
    """What a booking of these rows writes. `change`: what it does to the trades of the world,
    `links`: the trades logged by hand that it takes over, with their records."""
    source, change = world.source(now), change or LedgerChange()
    today: defaultdict[int, list[Trade]] = defaultdict(list)
    for t in source.trades.values():
        today[t.sku_id].append(t)

    def rests(t: Trade) -> tuple[int, tuple[Tie, ...]]:
        if links and t.trade_id in links:
            return source.home_of(t), (Tie(links[t.trade_id]),)
        old = source.links_of.get(t.trade_id, ())
        return source.home_of(t), tuple(Tie(k.record_id, k.booking, k.booked_at) for k in old)

    rows = fill(source, today, change, drafts, goods, rests, costs or {})
    left = source.trades.keys() - change.delete
    kept = [change.update.get(i, source.trades[i]) for i in left]
    core.validate([*kept, *(r.row.trade(1000 + i, 1000 + i) for i, r in enumerate(rows))])
    return rows


def seen(rows: Iterable[NewRow]) -> list[tuple[int, str, int | None, int, int]]:
    """(seconds after T0, side, house, units, total)"""
    return [(r.row.ts - T0, r.row.side, r.row.house, r.row.qty, r.row.total) for r in rows]


def linked(world: World, trade_id: int, record: str, guid: str = ALDA, booking: int = 1) -> None:
    world.links.append(Link(trade_id, record, guid, None, booking, THEN, None))


# --- 1: a move ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("home", "house", "other"),
    [(111, 111, 117), (111, 117, 111), (114, 114, 117), (114, 117, 114)],
)
def test_units_move_between_the_home_house_and_blackwater(
    home: int, house: int, other: int
) -> None:
    world = World(trades=[trade(1, 0, "buy", 4, 400, house=other)])
    rows = filled(world, new("sale", 100, "sell", 3, 900, house=house, home=home))
    assert seen(rows) == [(99, "move", other, 3, 0), (100, "sell", house, 3, 900)]
    move = rows[0]
    assert (move.row.to_house, move.row.source) == (house, "addon-fill")
    assert (move.key, move.why, move.ties) == ("sale", "move", (Tie("sale"),))
    assert (rows[1].key, rows[1].why, rows[1].ties) == ("sale", "", (Tie("sale"),))


@pytest.mark.parametrize(
    ("home", "house", "holds"),
    [(111, 111, 114), (114, 114, 111), (111, 117, 114), (114, 117, 111)],
)
def test_nothing_moves_between_the_factions(home: int, house: int, holds: int) -> None:
    world = World(trades=[trade(1, 0, "buy", 4, 400, house=holds)])
    rows = filled(world, new("sale", 100, "sell", 3, 900, house=house, home=home))
    assert seen(rows) == [(99, "adjust", house, 3, 0), (100, "sell", house, 3, 900)]


@pytest.mark.parametrize(
    ("home_house", "plays", "home"),
    [(111, [ORK], 111), (114, [ALDA], 114), (117, [ORK], 114), (117, [ALDA], 111), (117, [], 111)],
)
def test_a_trade_on_blackwater_without_a_record_belongs_to_the_home_house_of_the_user(
    home_house: int, plays: list[str], home: int
) -> None:
    """Goods do not come from Blackwater alone: with it as the user's home the character counts."""
    world = World(*(Play(guid=guid) for guid in plays), home_house=home_house)
    assert world.source().home == home


def test_a_trade_on_blackwater_belongs_to_the_house_of_its_character() -> None:
    ork = Play(guid=ORK)
    letter = ork.sold(200, 100, 5, 500, 25)
    each = [trade(i, 0, "buy", 5, 500, house=house) for i, house in ((1, 111), (2, 114), (3, 117))]
    world = World(ork, trades=[*each, trade(4, 100, "sell", 5, 500, house=117)])
    linked(world, 4, letter, ORK)
    assert seen(filled(world, change=LedgerChange(delete={3}))) == [(99, "move", 114, 5, 0)]


def test_units_that_a_trade_of_the_same_second_needs_do_not_move() -> None:
    world = World(
        trades=[trade(1, 0, "buy", 5, 500, house=117), trade(2, 100, "sell", 3, 300, house=117)]
    )
    rows = filled(world, new("sale", 100, "sell", 4, 900))
    assert seen(rows)[:2] == [(99, "move", 117, 2, 0), (99, "adjust", 111, 2, 0)]


def test_units_move_only_once() -> None:
    world = World(trades=[trade(1, 0, "buy", 5, 500, house=117)])
    rows = filled(world, *(new(name, 100, "sell", 4, 900) for name in ("first", "second")))
    assert [(r.key, r.row.side, r.row.qty) for r in rows if r.why] == [
        ("first", "move", 4),
        ("second", "move", 1),
        ("second", "adjust", 3),
    ]


@pytest.mark.parametrize(
    ("came", "guess"), [(99, (99, "move", 117, 4, 0)), (100, (99, "adjust", 111, 4, 0))]
)
def test_units_that_came_in_the_same_second_are_too_late_to_move(came: int, guess: object) -> None:
    world = World(trades=[trade(1, came, "buy", 5, 500, house=117)])
    rows = filled(world, new("sale", 100, "sell", 4, 900))
    assert seen(rows)[0] == guess


def test_a_guess_does_not_take_what_came_a_fraction_of_a_second_after_it() -> None:
    late = trade(1, 100, "buy", 5, 500, house=117)
    late = replace(late, ts=late.ts + timedelta(milliseconds=200))
    rows = filled(World(trades=[late]), new("sale", 101, "sell", 4, 900))
    assert seen(rows)[0] == (100, "adjust", 111, 4, 0)
    rows = filled(World(trades=[late]), new("sale", 102, "sell", 4, 900))
    assert seen(rows)[0] == (101, "move", 117, 4, 0)


# --- 2: goods of a merchant --------------------------------------------------------------


def test_goods_of_a_merchant_are_booked_whole_and_at_their_own_time() -> None:
    rows = filled(
        World(),
        new("craft", 100, "craft_in", 3, sku=THREAD),
        goods=[bought("visit", -60, 20, 200)],
    )
    assert seen(rows) == [(-60, "buy", 111, 20, 200), (100, "craft_in", 111, 3, 0)]
    buy = rows[0]
    assert (buy.row.source, buy.row.note) == ("addon", "")
    assert (buy.key, buy.why, buy.ties) == ("craft", "merchant", (Tie("visit"),))


def test_goods_of_a_merchant_that_nothing_needs_are_not_booked() -> None:
    world = World(trades=[trade(1, 0, "buy", 3, 30, sku=THREAD)])
    craft = new("craft", 100, "craft_in", 3, sku=THREAD)
    assert seen(filled(world, craft, goods=[bought("visit", 50, 20, 200)])) == [
        (100, "craft_in", 111, 3, 0)
    ]


def test_the_oldest_goods_of_a_merchant_are_used_first() -> None:
    goods = [bought(name, t, 2, 20) for name, t in (("first", 10), ("second", 20), ("third", 30))]
    rows = filled(World(), new("craft", 100, "craft_in", 3, sku=THREAD), goods=goods)
    assert [r.ties[0].record_id for r in rows if r.why == "merchant"] == ["first", "second"]


@pytest.mark.parametrize(("t", "side"), [(99, "buy"), (100, "adjust")])
def test_goods_of_a_merchant_come_before_the_trade_that_needs_them(t: int, side: str) -> None:
    rows = filled(
        World(), new("sale", 100, "sell", 3, 90), goods=[bought("v", t, 5, 50, sku=CLOTH)]
    )
    assert seen(rows)[0][:2] == (99, side)


def test_goods_of_a_merchant_serve_the_home_house_of_their_character_only() -> None:
    goods = [bought("horde", 10, 5, 50, home=114, sku=CLOTH)]
    rows = filled(World(), new("sale", 100, "sell", 3, 90), goods=goods)
    assert seen(rows)[0] == (99, "adjust", 111, 3, 0)
    rows = filled(World(), new("sale", 100, "sell", 3, 90, house=117, home=114), goods=goods)
    assert seen(rows)[0] == (10, "buy", 117, 5, 50)


def test_units_on_the_other_house_come_before_goods_of_a_merchant() -> None:
    world = World(trades=[trade(1, 0, "buy", 3, 300, house=117)])
    goods = [bought("visit", 50, 20, 200, sku=CLOTH)]
    rows = filled(world, new("sale", 100, "sell", 3, 90), goods=goods)
    assert seen(rows)[0] == (99, "move", 117, 3, 0)


def test_goods_of_a_merchant_that_are_needed_leave_nothing_to_move() -> None:
    world = World(trades=[trade(1, 0, "buy", 2, 200, house=117)])
    goods = [bought("visit", 50, 20, 200, sku=CLOTH)]
    rows = filled(world, new("sale", 100, "sell", 3, 90), goods=goods)
    assert seen(rows) == [(50, "buy", 111, 20, 200), (100, "sell", 111, 3, 90)]


@pytest.mark.parametrize("at", [0, 99])
def test_goods_of_a_merchant_can_move_on_in_the_same_second(at: int) -> None:
    goods = [bought("visit", at, 10, 100, sku=CLOTH)]
    drafts = new("home", 100, "sell", 3, 90), new("away", 100, "sell", 4, 90, house=117)
    assert seen(filled(World(), *drafts, goods=goods))[:2] == [
        (at, "buy", 111, 10, 100),
        (99, "move", 111, 4, 0),
    ]


def test_what_was_short_since_a_purchase_gets_its_goods_too() -> None:
    """The craft needs the goods, and once they are booked the sale before it finds them as well."""
    goods = [bought("visit", 0, 10, 100, sku=CLOTH)]
    sale, craft = merchant("sold", 50, 4), new("craft", 100, "craft_in", 3)
    assert seen(filled(World(), sale, goods=goods)) == []
    assert seen(filled(World(), sale, craft, goods=goods)) == [
        (0, "buy", 111, 10, 100),
        (50, "vendor_sell", 111, 4, 100),
        (100, "craft_in", 111, 3, 0),
    ]


def test_a_guess_made_since_a_purchase_is_made_anew() -> None:
    """Goods that went to Blackwater are there for the other character who sold before."""
    goods = [bought("visit", 0, 10, 100, sku=CLOTH)]
    horde = new("horde", 50, "sell", 5, 500, house=114, home=114)
    assert seen(filled(World(), horde, goods=goods))[0] == (49, "adjust", 114, 5, 0)
    later = new("later", 100, "sell", 3, 300, house=117)
    assert seen(filled(World(), horde, later, goods=goods)) == [
        (0, "buy", 117, 10, 100),
        (49, "move", 117, 5, 0),
        (50, "sell", 114, 5, 500),
        (100, "sell", 117, 3, 300),
    ]


def test_goods_of_a_merchant_keep_their_booking_or_get_that_of_the_trade() -> None:
    visit = bought("visit", 10, 5, 50, sku=CLOTH)[0]
    world = World(trades=[trade(1, 0, "buy", 5, 500), trade(2, 100, "sell", 3, 300)])
    linked(world, 2, "letter", booking=4)
    had = Tie("visit", 2, THEN)
    assert filled(world, goods=[(visit, had)], change=LedgerChange(delete={1}))[0].ties == (had,)
    assert filled(world, goods=[(visit, None)], change=LedgerChange(delete={1}))[0].ties == (
        Tie("visit", 4, THEN),
    )


# --- 3 and 4: the list price, and nothing known -------------------------------------------


def test_a_craft_takes_what_the_vendor_list_has_at_its_list_price() -> None:
    craft = new("craft", 100, "craft_in", 3, sku=THREAD)
    rows = filled(World(), craft, costs={(111, THREAD): 7})
    assert seen(rows)[0] == (99, "buy", 111, 3, 30)
    row = rows[0]
    assert (row.row.source, row.row.note) == ("addon-fill", "vendor reagent")
    assert (row.why, row.ties) == ("vendor", (Tie("craft"),))


def test_a_sale_does_not_take_them_from_the_vendor_list() -> None:
    rows = filled(World(), new("sale", 100, "sell", 3, 90, sku=THREAD))
    assert seen(rows)[0] == (99, "adjust", 111, 3, 0)


def test_nobody_knows_where_the_rest_comes_from() -> None:
    rows = filled(World(), new("sale", 100, "sell", 3, 90))
    assert seen(rows)[0] == (99, "adjust", 111, 3, 0)
    row = rows[0]
    assert (row.row.source, row.row.note) == ("addon-fill", "no purchase known")
    assert (row.key, row.why, row.ties) == ("sale", "unknown", (Tie("sale"),))


@pytest.mark.parametrize(
    ("costs", "total", "source"),
    [
        ({(111, CLOTH): 20}, 60, "form"),  # what the user says is no guess
        ({(111, CLOTH): 0}, 0, "addon-fill"),
        ({(117, CLOTH): 20, (111, LEATHER): 20}, 0, "addon-fill"),
    ],
)
def test_the_cost_that_the_user_types(
    costs: dict[tuple[int, int], int], total: int, source: str
) -> None:
    row = filled(World(), new("sale", 100, "sell", 3, 90), costs=costs)[0].row
    assert (row.side, row.total, row.source) == ("adjust", total, source)


def test_guesses_of_one_second_come_in_the_order_of_the_trades_that_need_them() -> None:
    """First in, first out: the typed cost is that of the new sale, not of the booked one."""
    world = World(trades=[trade(5, 100, "sell", 2, 200)])
    linked(world, 5, "letter")
    rows = filled(world, new("sale", 100, "sell", 3, 300), costs={(111, CLOTH): 7})
    assert seen(rows) == [
        (99, "adjust", 111, 2, 0),
        (99, "adjust", 111, 3, 21),
        (100, "sell", 111, 3, 300),
    ]


def test_a_typed_cost_does_not_hold_for_a_trade_that_was_there() -> None:
    world = World(trades=[trade(1, 0, "buy", 3, 30), trade(2, 100, "sell", 3, 300)])
    linked(world, 2, "letter", booking=4)
    guess = filled(world, costs={(111, CLOTH): 20}, change=LedgerChange(delete={1}))[0]
    assert (guess.row.total, guess.row.source) == (0, "addon-fill")
    assert (guess.key, guess.ties) == ("", (Tie("letter", 4, THEN),))


def test_the_four_rules_one_after_the_other() -> None:
    """10 needed: 2 lie on Blackwater, 3 and 4 were bought at merchants, 1 is on the list."""
    world = World(trades=[trade(1, 0, "buy", 2, 200, sku=THREAD, house=117)])
    goods = [bought("first", 10, 3, 30), bought("second", 20, 4, 40)]
    rows = filled(world, new("craft", 100, "craft_in", 10, sku=THREAD), goods=goods)
    assert [(r.why, r.row.qty, r.row.total) for r in rows] == [
        ("merchant", 3, 30),
        ("merchant", 4, 40),
        ("move", 2, 0),
        ("vendor", 1, 10),
        ("", 10, 0),
    ]


# --- what follows what -------------------------------------------------------------------


def test_the_rows_of_one_second_follow_the_order_of_the_entries() -> None:
    buy, sale = new("buy", 100, "buy", 3, 30), new("sale", 100, "sell", 3, 90)
    assert seen(filled(World(), buy, sale)) == [(100, "buy", 111, 3, 30), (100, "sell", 111, 3, 90)]
    assert seen(filled(World(), sale, buy))[0] == (99, "adjust", 111, 3, 0)


def test_trades_of_the_ledger_come_before_the_new_rows_of_their_second() -> None:
    world = World(trades=[trade(1, 100, "buy", 3, 30)])
    assert seen(filled(world, new("sale", 100, "sell", 3, 90))) == [(100, "sell", 111, 3, 90)]


def test_a_sale_to_a_merchant_comes_last_in_its_second() -> None:
    world = World(trades=[trade(1, 0, "buy", 5, 50)])
    rows = filled(world, merchant("sold", 100, 5), new("sale", 100, "sell", 4, 90))
    assert seen(rows) == [(100, "sell", 111, 4, 90), (100, "vendor_sell", 111, 1, 25)]


def test_a_lost_deposit_needs_no_units() -> None:
    lost = new("lost", 100, "deposit_lost", 5, 540)
    assert seen(filled(World(), lost)) == [(100, "deposit_lost", 111, 5, 540)]
    trades = [trade(1, 0, "buy", 5, 50), trade(2, 50, "deposit_lost", 5, 540)]
    world = World(trades=[*trades, trade(3, DAY, "sell", 5, 900)])
    assert seen(filled(world)) == []
    with pytest.raises(LedgerError, match="would lack 1 units"):
        filled(world, new("sale", 100, "sell", 1, 90))


def test_a_move_logged_by_hand_brings_its_units() -> None:
    trades = [
        trade(1, 0, "buy", 5, 50, house=117),
        trade(2, 50, "move", 5, 0, house=117, to_house=111),
    ]
    rows = filled(World(trades=trades), new("sale", 100, "sell", 5, 90))
    assert seen(rows) == [(100, "sell", 111, 5, 90)]


def test_a_trade_that_the_booking_changes_counts_in_its_new_form() -> None:
    world = World(trades=[trade(1, 0, "buy", 3, 30), trade(2, DAY, "sell", 3, 90)])
    linked(world, 2, "letter")
    more = LedgerChange(update={2: trade(2, DAY, "sell", 5, 150)})
    assert seen(filled(world, change=more)) == [(DAY - 1, "adjust", 111, 2, 0)]


def test_no_item_helps_another() -> None:
    world = World(trades=[trade(1, 0, "buy", 5, 50, sku=LEATHER)])
    goods = [bought("visit", 10, 5, 50, sku=LEATHER)]
    rows = filled(world, new("sale", 100, "sell", 3, 90), goods=goods)
    assert [(r.row.side, r.row.sku) for r in rows] == [("adjust", CLOTH), ("sell", CLOTH)]


# --- sales to merchants (3.7) ------------------------------------------------------------


@pytest.mark.parametrize(
    ("held", "sold"),
    [
        ({}, []),  # loot, as far as anybody knows
        ({111: 6}, [(111, 6, 150)]),
        ({111: 10}, [(111, 10, 250)]),
        ({117: 4}, [(117, 4, 100)]),
        ({111: 6, 117: 9}, [(111, 6, 150), (117, 4, 100)]),  # the home house first
        ({111: 6, 117: 3}, [(111, 6, 150), (117, 3, 75)]),
        ({114: 9}, []),
    ],
)
def test_ten_sold_to_a_merchant_at_25_each(
    held: dict[int, int], sold: list[tuple[int, int, int]]
) -> None:
    trades = [trade(i, 0, "buy", n, 90, house=h) for i, (h, n) in enumerate(held.items(), 1)]
    rows = filled(World(trades=trades), merchant("sold", 100, 10))
    assert seen(rows) == [(100, "vendor_sell", house, n, total) for house, n, total in sold]


def test_what_comes_after_a_sale_to_a_merchant_was_not_sold_to_him() -> None:
    world = World(trades=[trade(1, 0, "buy", 2, 20), trade(2, 200, "buy", 8, 80)])
    assert seen(filled(world, merchant("sold", 100, 10))) == [(100, "vendor_sell", 111, 2, 50)]


def test_a_sale_to_a_merchant_stays_away_from_the_houses_the_user_has_edited() -> None:
    trades = [trade(1, 0, "buy", 9, 90), trade(2, 0, "buy", 9, 90, house=117)]
    rows = filled(World(trades=trades), merchant("sold", 100, 10, avoid=(111,)))
    assert seen(rows) == [(100, "vendor_sell", 117, 9, 225)]


def test_parts_of_a_total_add_up() -> None:
    assert [part(100, done, 1, 3) for done in range(3)] == [33, 34, 33]


# --- trades logged by hand ---------------------------------------------------------------


def test_a_sale_to_a_merchant_gives_way_to_a_trade_logged_by_hand() -> None:
    world = World(trades=[trade(1, 0, "buy", 10, 600), trade(2, DAY, "sell", 4, 900, cut=45)])
    rows = filled(world, merchant("sold", 100, 10))
    assert seen(rows) == [(100, "vendor_sell", 111, 6, 150)]


def test_the_latest_sale_to_a_merchant_gives_way_first() -> None:
    world = World(trades=[trade(1, 0, "buy", 10, 600), trade(2, DAY, "sell", 6, 900)])
    rows = filled(world, *(merchant(f"sold {t}", t, 5) for t in (100, 200)))
    assert seen(rows) == [(100, "vendor_sell", 111, 4, 100)]
    world.trades[2] = trade(2, DAY, "sell", 2, 900)
    rows = filled(world, *(merchant(f"sold {t}", t, 5) for t in (100, 200)))
    assert seen(rows) == [(100, "vendor_sell", 111, 5, 125), (200, "vendor_sell", 111, 3, 75)]


def test_a_sale_to_a_merchant_after_the_trade_keeps_its_units() -> None:
    trades = [
        trade(1, 0, "buy", 10, 600),
        trade(2, 150, "sell", 4, 900),
        trade(3, 160, "buy", 5, 50),
    ]
    rows = filled(World(trades=trades), *(merchant(f"sold {t}", t, 8) for t in (100, 200)))
    assert seen(rows) == [(100, "vendor_sell", 111, 6, 150), (200, "vendor_sell", 111, 5, 125)]


def test_first_a_sale_out_of_the_same_house_gives_way() -> None:
    """Also when one out of the other house is later."""
    trades = [trade(1, 0, "buy", 5, 50), trade(2, 0, "buy", 5, 50, house=117)]
    world = World(trades=[*trades, trade(3, DAY, "sell", 5, 900)])
    home, away = merchant("home", 100, 5, avoid=(117,)), merchant("away", 200, 5, avoid=(111,))
    assert seen(filled(world, home, away)) == [(200, "vendor_sell", 117, 5, 125)]


def test_a_sale_to_a_merchant_that_gives_way_takes_from_the_other_house() -> None:
    trades = [trade(1, 0, "buy", 5, 50), trade(2, 0, "buy", 5, 50, house=117)]
    world = World(trades=[*trades, trade(3, DAY, "sell", 5, 900)])
    rows = filled(world, merchant("sold", 100, 5))
    assert seen(rows) == [(100, "vendor_sell", 117, 5, 125)]


@pytest.mark.parametrize(("house", "other"), [(111, 117), (117, 111)])
def test_then_a_sale_out_of_the_other_house_gives_way(house: int, other: int) -> None:
    """It left the auction there without units, which then came from the house of the trade. One
    of the other faction, later still, has nothing to do with it."""
    trades = [trade(i, 0, "buy", 5, 50, house=at) for i, at in ((1, 111), (2, 114), (3, 117))]
    world = World(trades=[*trades, trade(4, DAY, "sell", 5, 900, house=house)])
    sold = merchant("sold", 100, 5, avoid=(house,)), merchant("horde", 300, 5, home=114)
    rows = filled(world, *sold, new("sale", 200, "sell", 5, 500, house=other))
    assert seen(rows) == [(200, "sell", other, 5, 500), (300, "vendor_sell", 114, 5, 125)]


def test_last_a_sale_of_the_other_faction_gives_way() -> None:
    """The Horde auction found nothing on 114 any more and took its unit from Blackwater."""
    trades = [trade(1, 0, "buy", 1, 10, house=114), trade(2, 0, "buy", 5, 50, house=117)]
    world = World(trades=[*trades, trade(3, DAY, "sell", 5, 900, house=117)])
    sold = [merchant(f"sold {t}", t, 1, home=114) for t in (100, 300)]
    auction = new("auction", 200, "sell", 1, 90, house=114, home=114)
    assert seen(filled(world, *sold, auction)) == [(200, "sell", 114, 1, 90)]


def test_a_trade_logged_by_hand_that_nothing_can_help_is_named() -> None:
    world = World(trades=[trade(1, 0, "buy", 10, 600), trade(7, DAY, "sell", 10, 900)])
    with pytest.raises(LedgerError, match="a trade logged by hand would lack 4 units") as refused:
        filled(world, new("letter", 100, "sell", 4, 360))
    assert refused.value.trade_id == 7


def test_a_trade_logged_by_hand_gets_as_much_as_it_lacks_without_the_booking() -> None:
    world = World(trades=[trade(1, 0, "buy", 2, 20), trade(2, DAY, "sell", 5, 900)])
    rows = filled(world)
    assert seen(rows) == [(DAY - 1, "adjust", 111, 3, 0)]
    assert (rows[0].key, rows[0].ties) == ("", ())
    with pytest.raises(LedgerError, match="would lack 1 units"):
        filled(world, new("letter", 100, "sell", 1, 90))


def test_what_one_trade_logged_by_hand_lacks_already_is_no_excuse_for_another() -> None:
    old = [trade(1, 0, "sell", 3, 270), trade(2, 50, "buy", 5, 300)]
    world = World(trades=[*old, trade(3, DAY, "sell", 5, 450)])
    with pytest.raises(LedgerError, match="would lack 2 units") as refused:
        filled(world, new("letter", 100, "sell", 2, 180))
    assert refused.value.trade_id == 3


def test_a_sale_to_a_merchant_that_is_made_again_owes_nothing_to_a_trade_logged_by_hand() -> None:
    """Without the guess of the last booking, the trade lacks units today as well."""
    old = [trade(1, 0, "buy", 10, 600), trade(2, 100, "vendor_sell", 10, 250)]
    world = World(trades=[*old, trade(3, DAY, "sell", 4, 900)])
    rows = filled(world, merchant("sold", 100, 10), change=LedgerChange(delete={2}))
    assert seen(rows) == [(100, "vendor_sell", 111, 10, 250), (DAY - 1, "adjust", 111, 4, 0)]


def test_goods_of_a_merchant_help_a_trade_logged_by_hand() -> None:
    world = World(trades=[trade(1, 0, "buy", 5, 50), trade(2, DAY, "sell", 5, 900)])
    goods = [bought("visit", 50, 5, 40, sku=CLOTH)]
    rows = filled(world, new("letter", 100, "sell", 5, 450), goods=goods)
    assert seen(rows) == [(50, "buy", 111, 5, 40), (100, "sell", 111, 5, 450)]


def test_a_trade_of_the_addon_gets_all_that_it_lacks() -> None:
    world = World(trades=[trade(1, 0, "buy", 10, 600), trade(2, DAY, "sell", 10, 900)])
    other = new("other", 100, "sell", 4, 360)
    lacking = [(100, "sell", 111, 4, 360), (DAY - 1, "adjust", 111, 4, 0)]
    assert seen(filled(world, other, links={2: "letter"})) == lacking  # it takes it over now
    linked(world, 2, "letter")
    assert seen(filled(world, other)) == lacking


def test_a_trade_from_before_the_time_of_the_links_counts_as_one_of_the_addon() -> None:
    """Nobody can tell any more, and a guess does no harm."""
    world = World(trades=[trade(1, 0, "buy", 10, 600), trade(2, DAY, "sell", 10, 900)])
    rows = filled(world, new("other", 100, "sell", 4, 360), now=T0 + 90 * DAY)
    assert seen(rows)[1] == (DAY - 1, "adjust", 111, 4, 0)


# --- files made by hand ------------------------------------------------------------------


def test_the_ledger_holds_when_nothing_is_walked_again(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "AGAIN", 0)
    goods = [bought("visit", 0, 10, 100, sku=CLOTH)]
    sale, craft = merchant("sold", 50, 4), new("craft", 100, "craft_in", 3)
    rows = filled(World(), sale, craft, goods=goods)
    assert seen(rows) == [(0, "buy", 111, 10, 100), (100, "craft_in", 111, 3, 0)]
    world = World(trades=[trade(1, 0, "buy", 10, 600), trade(2, DAY, "sell", 4, 900)])
    with pytest.raises(LedgerError, match="a trade logged by hand would lack 4 units"):
        filled(world, merchant("sold", 100, 10))


def test_sales_to_merchants_give_way_as_long_as_there_are_steps_left(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = World(trades=[trade(1, 0, "buy", 10, 600), trade(2, DAY, "sell", 10, 900)])
    sold = merchant("first", 100, 6), merchant("second", 200, 4)
    assert filled(world, *sold) == []
    monkeypatch.setattr(module, "AGAIN", 1)
    with pytest.raises(LedgerError, match="a trade logged by hand would lack"):
        filled(world, *sold)


def test_the_goods_that_join_a_walk_count_as_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each of 100 purchases comes before a sale to a merchant that was short, so each of them
    begins the walk anew."""
    monkeypatch.setattr(module, "AGAIN", 50)
    walked = []
    once = module._Walk._once

    def counted(walk: module._Walk) -> bool:
        walked.append(len(walk.steps) + len(walk.came))
        return once(walk)

    monkeypatch.setattr(module._Walk, "_once", counted)
    goods = [bought(f"visit {i}", i, 1, 3, sku=CLOTH) for i in range(100)]
    rows = filled(World(), merchant("sold", 200, 500), new("sale", 300, "sell", 100), goods=goods)
    assert len(rows) >= 101
    assert sum(walked) < 100


def test_thousands_of_purchases_that_each_change_what_came_before() -> None:
    n = 5_000
    goods = [bought(f"visit {i}", i, 1, 3, sku=CLOTH) for i in range(n)]
    drafts = [merchant(f"sold {i}", n + i, 1000) for i in range(n)]
    drafts += [new(f"craft {i}", 2 * n + i, "craft_in", 1) for i in range(n)]
    start = time.perf_counter()
    rows = filled(World(), *drafts, goods=goods)
    assert time.perf_counter() - start < 20
    assert sum(r.row.qty for r in rows if r.row.side == "craft_in") == n
    assert max(r.row.ts for r in rows) < NOW
