"""P18: booking, "Undo" and "Put back" (spec 13 sections 3.8, 3.9 and 4, stock answers of 5).

The entries are written by hand (`Evening`), so that no reader is needed. One of the "files made
by hand" goes through all of them: only they show how large its correction becomes.
"""

from __future__ import annotations

import random
import time
import tracemalloc
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from contextlib import AbstractContextManager, nullcontext
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from fah.addon import booking
from fah.addon.interpret import interpret
from fah.addon.model import (
    BIGINT,
    DAY,
    GUESS,
    INT,
    Answer,
    AnswerError,
    Closed,
    Correction,
    Hand,
    HandAnswer,
    Interpretation,
    Kind,
    LedgerChange,
    Opened,
    Plan,
    Proposal,
    Question,
    Request,
    Row,
    ShopBack,
    ShopBuy,
    ShopSale,
    Source,
    StockAnswer,
)
from fah.ledger import core
from fah.ledger.core import LedgerError, Trade
from tests.addon.records import (
    ALDA,
    BAG,
    BOLT,
    CLOTH,
    HOUR,
    LEATHER,
    NOW,
    ORK,
    SCALE,
    T0,
    THREAD,
    Play,
    World,
    entry,
    trade,
)

GOLD = 10_000
BOOK, LEAVE = Answer("book"), Answer("leave")
NOTHING = Request({}, {}, {}, False)
HOMES = {ALDA: 111, ORK: 114}


class Evening:
    """The world of a user, and what its records say. As the readers do it, an entry is offered
    as long as nothing is decided about its records, and closed when it has no trade."""

    def __init__(self, *trades: Trade, **world: Any) -> None:
        self.plays = {guid: Play(guid=guid, db=f"AAAA000{n}") for n, guid in enumerate(HOMES, 1)}
        self.world = World(*self.plays.values(), trades=trades, **world)
        self.entries: list[Proposal] = []
        self.hands: dict[str, Hand] = {}  # sale to a merchant -> trades logged by hand
        self.sold: dict[str, ShopSale] = {}
        self.bought: list[ShopBuy] = []
        self.shares: dict[str, str] = {}

    # --- what the records say ---

    def upload(self) -> None:
        self.world.add(*self.plays.values())

    def offer(self, kind: Kind, record: str, *rows: Row, guid: str = ALDA, **fields: Any) -> str:
        """An entry that rests on this record or on the `records` named; returns its key."""
        p = entry(kind, 0, *rows, guid=guid, **({"records": [record]} | fields))
        p.key = f"{kind}:{record}"
        self.entries.append(p)
        self.upload()
        return p.key

    def purchase(
        self,
        t: int,
        qty: int,
        total: int,
        *,
        house: int | None = 111,
        sku: int = CLOTH,
        guid: str = ALDA,
        **fields: Any,
    ) -> str:
        record = self.plays[guid].buy(t - 2, qty, total, sku)
        row = Row(T0 + t, house, sku, "buy", qty, total)
        return self.offer("purchase", record, row, guid=guid, **fields)

    def sale(
        self,
        t: int,
        qty: int,
        total: int,
        cut: int = 0,
        *,
        house: int | None = 111,
        sku: int | None = CLOTH,
        guid: str = ALDA,
        **fields: Any,
    ) -> str:
        record = self.plays[guid].sold(t + 60, t, qty, total, cut)
        row = Row(T0 + t, house, sku, "sell", qty, total, cut)
        return self.offer("sale", record, row, guid=guid, **fields)

    def craft(self, t: int, need: Mapping[int, int], sku: int, qty: int, **fields: Any) -> str:
        record = self.plays[ALDA].cast(t, 901)
        rows = [Row(T0 + t, 111, i, "craft_in", n, 0, craft=record) for i, n in need.items()]
        made = Row(T0 + t, 111, sku, "craft_out", qty, 0, craft=record)
        return self.offer("craft", record, *rows, made, **fields)

    def lost(
        self, t: int, qty: int, total: int, *, house: int = 111, sku: int = CLOTH, **fields: Any
    ) -> str:
        record = self.plays[ALDA].back(t + 60, t, qty, sku)
        return self.offer(
            "lost", record, Row(T0 + t, house, sku, "deposit_lost", qty, total), **fields
        )

    def corrects(self, *changes: tuple[int, int, int]) -> str:
        """News about booked trades: (trade, units, copper) more than they have."""
        record = self.plays[ALDA].won(200, 100, 1, 1)
        return self.offer("correction", record, changes=[Correction(*c) for c in changes])

    def to_merchant(
        self,
        t: int,
        units: int,
        price: int = 25,
        *,
        sku: int = CLOTH,
        guid: str = ALDA,
        hand: Hand | None = None,
    ) -> str:
        """Goods sold to a merchant; returns the key of the entry."""
        record = f"{self.plays[guid].shop(t, (sku, -units, price, 0, 0))}-1"
        sale = ShopSale(record, guid, HOMES[guid], T0 + t, sku, units, price, True)
        self.sold[record] = sale
        self.hands |= {record: hand} if hand else {}
        self.upload()
        return f"merchant:{record}"

    def bought_back(self, t: int, key: str, units: int, *, sure: bool = True) -> str:
        """Units of that sale that a later visit bought back; returns the record."""
        sale = self.sold[key.split(":")[1]]
        record = f"{self.plays[sale.guid].shop(t, (sale.sku, units, sale.price, 0, 0))}-1"
        sale.back.append(ShopBack(record, units, sure))
        self.upload()
        return record

    def from_merchant(
        self, t: int, units: int, total: int, *, sku: int = THREAD, guid: str = ALDA
    ) -> str:
        """Goods bought at a merchant; returns the record."""
        record = f"{self.plays[guid].shop(t + 60, (sku, units, 0, total, units))}-1"
        self.bought.append(ShopBuy(record, guid, HOMES[guid], T0 + t, sku, units, total))
        self.upload()
        return record

    def found(self, source: Source) -> Interpretation:
        """What the readers would say now."""
        here = self.world.records
        out = Interpretation(
            shares={r: like for r, like in self.shares.items() if source.state([r]) == "open"},
            bought=sorted((b for b in self.bought if b.record in here), key=lambda b: b.ts),
            sold={r: sale for r, sale in self.sold.items() if r in here},
        )
        entries = [*self.entries, *self._merchants(source)]
        for p in sorted(entries, key=lambda p: p.ts):
            gone = any(c.trade_id not in source.links_of for c in p.changes)
            if gone or any(r not in here for r in p.records):
                continue
            state = source.state(p.records)
            if state == "open":
                out.proposals.append(p)
            elif state != "booked":
                out.closed.append(Closed(p, state))
        return out

    def _merchants(self, source: Source) -> Iterable[Proposal]:
        """An entry for each sale to a merchant, and a correction for each line that has bought
        units back since a sale was booked."""
        news: dict[str, Proposal] = {}
        for record, sale in self.sold.items():
            state = source.state([record])
            lines = [b for b in sale.back if source.state([b.record]) == "open"]
            if state != "booked":
                back = [b.record for b in lines if b.sure]
                others = [b.record for b in sale.back if source.state([b.record]) == "booked"]
                n = sale.net([*back, *others])
                row = Row(sale.ts, None, sale.sku, "vendor_sell", n, n * sale.price)
                p = entry("merchant", 0, row, guid=sale.guid, records=[record, *back])
                p.key, p.short = f"merchant:{record}", len(back) < len(lines)
                p.hand = self.hands.get(record)
                if n:
                    yield p
            for b in lines if state == "booked" else ():
                if b.record not in news:
                    p = entry("correction", 0, records=[b.record], short=not b.sure)
                    news[b.record], p.key = p, f"correction:{b.record}"
                rest, trades = b.units, [source.trades[i] for i in source.trades_of[record]]
                for t in sorted(trades, key=lambda t: (t.house_id != 117, t.trade_id)):
                    if n := min(rest, t.qty):
                        change = Correction(t.trade_id, -n, -n * sale.price)
                        news[b.record].changes.append(change)
                    rest -= n
        yield from news.values()

    # --- what the user does ---

    def review(self, **source: Any) -> Opened:
        now = self.world.source(**source)
        return booking.review(now, self.found(now))

    def offered(self) -> list[str]:
        return [p.key for p in self.review().found.proposals]

    def book(
        self,
        answers: Mapping[str, Answer] | None = None,
        *,
        costs: Mapping[tuple[int, int], int] | None = None,
        stock: Mapping[int, StockAnswer] | None = None,
        wallet: bool = False,
        now: int = NOW,
    ) -> int:
        """Books these answers, without any what the page has ticked. Returns the number."""
        opened = self.review()
        if answers is None:
            answers = booking.defaults(opened.found).answers
        change = booking.book(opened, Request(answers, costs or {}, stock or {}, wallet))
        return self.world.apply(change, now=now)

    def undo(self, number: int) -> None:
        source = self.world.source()
        self.world.apply(booking.undo(source, self.found(source), number), number)

    def put_back(self, *keys: str) -> None:
        self.world.apply(booking.put_back(self.found(self.world.source()), keys))

    def log(self, *trades: Trade) -> None:
        """Trades that the user logs by hand between two bookings."""
        self.world.trades |= {t.trade_id: t for t in trades}
        self.world.next_id = max(self.world.next_id, *(t.trade_id + 1 for t in trades))

    def edit(self, trade_id: int, **fields: Any) -> None:
        """What `PUT /api/trades/{id}` does to a row of the addon."""
        t = replace(self.world.trades[trade_id], source="form", **fields)
        price = (2 * t.total + abs(t.qty)) // (2 * abs(t.qty))
        self.world.trades[trade_id] = replace(t, unit_price=price)

    def delete(self, *trades: int) -> None:
        self.world.apply(LedgerChange(delete=set(trades)))

    # --- what the tests look at ---

    def ledger(self) -> list[tuple[int, str, int, int, int]]:
        """(seconds after T0, side, house, units, total) in the order of the ledger."""
        return [
            (int(t.ts.timestamp()) - T0, t.side, t.house_id, t.qty, t.total)
            for t in core.order(self.world.trades.values())
        ]

    def only(self, side: str, **fields: Any) -> Trade:
        """The one trade of this kind."""
        like = fields | {"side": side}
        (t,) = (
            t
            for t in self.world.trades.values()
            if all(getattr(t, name) == value for name, value in like.items())
        )
        return t

    def records(self, t: Trade) -> list[str]:
        return [k.record_id for k in self.world.links if k.trade_id == t.trade_id]

    def picture(self) -> object:
        """Ledger, links and decisions. A row that is made again may have a new id."""
        links = [(k.record_id, k.booking, k.booked_at, k.before) for k in self.world.links]
        at = [k.trade_id for k in self.world.links]
        trades = [
            (
                replace(t, trade_id=0, batch=t.batch and 1),
                i if t.source == "form" else 0,
                sorted(link for link, trade_id in zip(links, at, strict=True) if trade_id == i),
            )
            for i, t in self.world.trades.items()
        ]
        return sorted(trades, key=repr), dict(self.world.decisions)


def record_of(key: str) -> str:
    return key.split(":", 1)[1]


def asks(what: str, *choices: int) -> Question:
    return Question(f"{what}:x", "house" if what == "house" else "sku", choices, ALDA, T0, None)


# --- later news (3.2) ---------------------------------------------------------------------


def test_a_correction_changes_the_booked_trade_by_the_difference() -> None:
    evening = Evening()
    evening.purchase(100, 10, 9_590)
    evening.book()
    evening.corrects((1, 0, 10))  # the letter says 9,600
    evening.book()
    t = evening.world.trades[1]
    assert (t.qty, t.total, t.unit_price) == (10, 9_600, 960)
    assert evening.offered() == []


def test_a_correction_leaves_the_rest_of_what_the_user_edited() -> None:
    evening = Evening()
    evening.purchase(100, 10, 9_590)
    evening.book()
    evening.edit(1, qty=8, total=7_000)
    evening.corrects((1, 0, 10))
    evening.book()
    assert evening.ledger() == [(100, "buy", 111, 8, 7_010)]


def test_a_part_was_booked_from_its_letter_and_then_the_whole_purchase_came() -> None:
    evening = Evening()
    evening.purchase(100, 320, 32_000)
    evening.book()
    evening.corrects((1, 160, 16_000))
    evening.book()
    assert evening.ledger() == [(100, "buy", 111, 480, 48_000)]


def test_two_corrections_of_one_trade_add_up() -> None:
    evening = Evening()
    evening.purchase(100, 10, 1_000)
    evening.book()
    evening.corrects((1, 2, 150))
    evening.corrects((1, -1, -50))
    evening.book()
    assert evening.ledger() == [(100, "buy", 111, 11, 1_100)]


def test_a_correction_that_leaves_nothing_deletes_the_trade_and_opens_all_records() -> None:
    evening = Evening()
    key = evening.purchase(100, 10, 9_590)
    evening.book()
    gone = evening.corrects((1, -10, -9_590))
    evening.corrects((1, 2, 100))  # nothing is left that it could change
    assert evening.world.decisions == {record_of(key): "booked"}
    evening.book()
    assert (evening.ledger(), evening.world.links, evening.world.decisions) == ([], [], {})
    assert evening.world.records.keys() >= {record_of(key), record_of(gone)}


def test_a_record_stays_booked_as_long_as_one_of_its_trades_is_left() -> None:
    """One letter that was logged as two trades, of which a correction deletes the second."""
    trades = [trade(1, 200, "buy", 8, 800), trade(2, 210, "buy", 2, 200)]
    evening = Evening(*trades)
    key = evening.purchase(100, 10, 1_000, hand=Hand((1, 2), "take"))
    evening.book()
    news = evening.corrects((1, -1, -100), (2, -2, -200))
    evening.book()
    assert evening.ledger() == [(100, "buy", 111, 7, 700)]
    assert evening.world.decisions == {record_of(key): "booked", record_of(news): "booked"}
    assert evening.records(evening.world.trades[1]) == [record_of(key), record_of(news)]


def test_a_record_stays_booked_as_long_as_the_user_has_used_goods_of_it() -> None:
    sold = trade(2, 100, "sell", 3, 300), trade(3, 100, "sell", 4, 400)
    evening = Evening(trade(1, 0, "buy", 7, 70), *sold)
    record = record_of(evening.sale(100, 7, 700, hand=Hand((2, 3), "take")))
    evening.book()
    evening.edit(3, side="adjust", qty=-4)
    evening.corrects((2, -3, -300))
    evening.book()
    assert (sorted(evening.world.trades), evening.world.decisions[record]) == ([1, 3], "booked")


def test_a_correction_never_makes_money_negative() -> None:
    evening = Evening()
    evening.purchase(100, 10, 10)
    evening.book()
    evening.corrects((1, 0, -20))
    evening.book()
    assert evening.ledger() == [(100, "buy", 111, 10, 0)]


# --- sales and lost deposits (3.4, 3.5) ----------------------------------------------------


@pytest.mark.parametrize(("house", "cut", "profit"), [(111, 800, 7_200), (117, 0, 8_000)])
def test_the_sale_of_8_units_out_of_a_posting_of_20(house: int, cut: int, profit: int) -> None:
    evening = Evening(trade(1, 0, "buy", 20, 20_000, house=house))
    evening.sale(5_000, 8, 16_000, cut, house=house)
    evening.book()
    assert evening.world.rows("sell") == [("sell", house, CLOTH, 8, 16_000, cut)]
    assert evening.world.profits() == [profit]


def test_what_proves_a_sale_is_linked_with_it_and_not_decided() -> None:
    evening = Evening(trade(1, 0, "buy", 20, 20_000))
    notice = evening.plays[ALDA].add(1_400, "notice", what=4)
    key = evening.sale(5_000, 8, 16_000, 800, evidence=[notice])
    evening.book()
    assert evening.records(evening.only("sell")) == [record_of(key), notice]
    assert evening.world.decisions == {record_of(key): "booked"}


def test_two_returned_letters_of_a_day_are_one_row_with_the_strategy_of_the_oldest_lot() -> None:
    bought = trade(1, -HOUR, "buy", 2, 100, strategy="dip")
    later = trade(2, -60, "buy", 2, 100, strategy="flip")
    evening = Evening(bought, later)
    letters = [evening.lost(100, 1, 50), evening.lost(201, 1, 60)]
    evening.book()
    lost = evening.only("deposit_lost")
    assert evening.ledger()[-1] == (201, "deposit_lost", 111, 2, 110)
    assert lost.strategy == "dip"
    assert evening.records(lost) == [record_of(key) for key in letters]
    assert set(evening.world.decisions.values()) == {"booked"}


def test_lost_deposits_of_other_items_houses_and_days_have_rows_of_their_own() -> None:
    evening = Evening()
    midnight = 5 * HOUR  # 23:00 UTC, when the day ends in Paris
    evening.lost(midnight - 1, 1, 50)
    evening.lost(midnight - 2, 1, 40, house=117)
    evening.lost(midnight - 3, 1, 30, sku=LEATHER)
    evening.lost(midnight, 1, 20)
    evening.book()
    lost = sorted(t.total for t in evening.world.trades.values())
    assert lost == [20, 30, 40, 50]


def test_a_lost_deposit_of_goods_that_nobody_holds_has_no_strategy() -> None:
    """Not that of units on another house, bought later or sold before either."""
    evening = Evening(
        trade(1, -HOUR, "buy", 2, 100, strategy="dip"),
        trade(2, 50, "sell", 2, 300),
        trade(3, 60, "buy", 2, 100, strategy="dip", house=117),
        trade(4, 200, "buy", 2, 100, strategy="dip"),
    )
    evening.lost(100, 1, 50)
    evening.book()
    assert evening.only("deposit_lost").strategy is None


def test_a_lost_deposit_gets_the_strategy_of_a_purchase_as_the_booking_leaves_it() -> None:
    evening = Evening(trade(1, 300, "buy", 5, 500, strategy="dip"))
    evening.purchase(100, 5, 450, hand=Hand((1,), "take"))  # it was logged after the letter came
    evening.lost(200, 1, 50)
    evening.book()
    assert evening.only("deposit_lost").strategy == "dip"


def test_no_row_but_a_lost_deposit_gets_a_strategy_afterwards() -> None:
    evening = Evening(trade(1, 0, "buy", 5, 500, strategy="dip"))
    evening.lost(100, 1, 50)
    evening.book()
    evening.sale(200, 5, 900)
    evening.book()
    assert (evening.only("deposit_lost").strategy, evening.only("sell").strategy) == ("dip", None)


# --- sales to merchants (3.7) --------------------------------------------------------------


@pytest.mark.parametrize(
    ("held", "sold", "price", "total"), [(300, 300, 33, 9_900), (6, 10, 25, 150)]
)
def test_only_units_that_the_ledger_holds_are_sold_to_a_merchant(
    held: int, sold: int, price: int, total: int
) -> None:
    evening = Evening(trade(1, 0, "buy", held, 60))
    key = evening.to_merchant(100, sold, price)
    evening.book()
    t = evening.only("vendor_sell")
    assert (t.qty, t.total, t.unit_price) == (held, total, price)
    assert evening.records(t) == [record_of(key)]
    assert evening.offered() == []


def test_a_sale_to_a_merchant_of_goods_that_nobody_holds_stays_open_and_hidden() -> None:
    evening = Evening()
    key = evening.to_merchant(100, 10)
    assert evening.review().hidden == {key}
    evening.book()
    assert (evening.ledger(), evening.world.decisions) == ([], {})
    evening.purchase(50, 6, 60)  # it comes later, from another computer
    assert evening.review().hidden == set()
    evening.book()
    assert evening.ledger()[-1] == (100, "vendor_sell", 111, 6, 150)
    assert set(evening.world.decisions.values()) == {"booked"}
    had, key = evening.picture(), evening.to_merchant(200, 4)  # nothing is left for this one
    assert evening.review().hidden == {key}
    evening.book()
    assert evening.picture() == had


def test_a_sale_to_a_merchant_that_waits_for_the_user_is_not_hidden() -> None:
    evening = Evening()
    key = evening.to_merchant(100, 10)
    evening.bought_back(200, key, 2, sure=False)
    opened = evening.review()
    assert opened.found.proposals[0].short
    assert opened.hidden == set()


def test_a_sale_to_a_merchant_that_the_user_has_logged_is_not_hidden() -> None:
    evening = Evening(trade(1, 0, "buy", 9, 90), trade(2, 130, "vendor_sell", 4, 90))
    evening.to_merchant(100, 4, hand=Hand((2,), "take"))
    opened = evening.review()
    assert opened.found.proposals[0].ticked
    assert (opened.first and opened.first.rows, opened.hidden) == ([], set())


def test_what_the_ledger_holds_now_counts_while_it_refuses_the_booking() -> None:
    evening = Evening(trade(1, 0, "buy", 10, 600), trade(2, DAY, "sell", 10, 900))
    evening.sale(100, 4, 360)
    nothing = evening.to_merchant(200, 5)
    evening.to_merchant(200, 5, sku=LEATHER)
    evening.log(trade(3, 0, "buy", 5, 50, sku=LEATHER))
    opened = evening.review()
    assert opened.first is None
    assert opened.refused is not None
    assert opened.refused.trade_id == 2
    assert opened.hidden == {nothing}


def test_goods_that_were_bought_back_are_no_longer_sold() -> None:
    evening = Evening(trade(1, 0, "buy", 5, 500))
    key = evening.to_merchant(100, 5)
    evening.book()
    back = evening.bought_back(200, key, 2)
    evening.book()
    t = evening.only("vendor_sell")
    assert (t.qty, t.total) == (3, 75)
    assert evening.records(t) == [record_of(key), back]
    assert evening.world.decisions == {record_of(key): "booked", back: "booked"}


def test_when_all_was_bought_back_the_sale_goes_and_its_records_are_open_again() -> None:
    evening = Evening(trade(1, 0, "buy", 5, 500))
    key = evening.to_merchant(100, 5)
    evening.book()
    evening.bought_back(200, key, 5)
    evening.book()
    assert evening.world.rows() == [("buy", 111, CLOTH, 5, 500, 0)]
    assert (evening.world.links, evening.world.decisions, evening.offered()) == ([], {}, [])


def test_of_a_sale_to_a_merchant_that_the_user_had_logged_all_was_bought_back() -> None:
    """His trade stays his: it gets the money of the addon, and loses the units that come back."""
    evening = Evening(trade(1, 0, "buy", 9, 90), trade(2, 130, "vendor_sell", 4, 90, note="mine"))
    key = evening.to_merchant(100, 4, hand=Hand((2,), "take"))
    evening.book()
    for t, back, units, total in ((200, 1, 3, 75), (300, 2, 1, 25)):
        evening.bought_back(t, key, back)
        evening.book()
        assert evening.ledger()[1:] == [(100, "vendor_sell", 111, units, total)]
    assert evening.only("vendor_sell").note == "mine"
    evening.bought_back(400, key, 1)
    evening.book()
    assert evening.ledger() == [(0, "buy", 111, 9, 90)]
    assert (evening.world.links, evening.world.decisions, evening.offered()) == ([], {}, [])


def test_a_correction_of_a_sale_to_a_merchant_that_changes_none_of_its_units_is_booked() -> None:
    """10 sold with 6 held, then 2 bought back: 8 stay sold, and still only 6 of them were held."""
    evening = Evening(trade(1, 0, "buy", 6, 600))
    key = evening.to_merchant(100, 10)
    evening.book()
    back = evening.bought_back(200, key, 2)
    evening.book()
    t = evening.only("vendor_sell")
    assert (t.qty, evening.records(t)) == (6, [record_of(key), back])
    assert evening.world.decisions == {record_of(key): "booked", back: "booked"}


@pytest.mark.parametrize(
    ("side", "qty", "rest"),
    [("vendor_sell", 4, 5), ("vendor_sell", 7, 3), ("sell", 5, 5), ("adjust", -5, 5)],
    ids=["fewer units", "more units", "an auction", "used by me"],
)
def test_of_a_sale_out_of_two_houses_the_user_has_edited_one_row(
    side: str, qty: int, rest: int
) -> None:
    """The other one gets no more than it had, though there would be enough to sell now."""
    evening = Evening(trade(1, 0, "buy", 5, 500), trade(2, 0, "buy", 5, 500, house=117))
    evening.to_merchant(DAY, 10)
    evening.book()
    evening.log(trade(90, 10, "buy", 9, 90), trade(91, 10, "buy", 9, 90, house=117))
    row = evening.only("vendor_sell", house_id=111).trade_id
    evening.edit(row, side=side, qty=qty, total=100)
    evening.book()
    assert [row for row in evening.ledger() if row[0] == DAY] == [
        (DAY, side, 111, qty, 100),
        (DAY, "vendor_sell", 117, rest, 25 * rest),
    ]


def test_a_sale_to_a_merchant_stays_booked_when_only_what_the_user_used_is_left_of_it() -> None:
    evening = Evening(trade(1, 0, "buy", 5, 500), trade(2, 0, "buy", 5, 500, house=117))
    key = evening.to_merchant(DAY, 10)
    evening.book()
    evening.edit(evening.only("vendor_sell", house_id=111).trade_id, side="adjust", qty=-5)
    evening.sale(HOUR, 5, 900, house=117)  # these were not sold to a merchant after all
    evening.book()
    assert evening.world.rows("vendor_sell") == []
    assert (evening.world.decisions[record_of(key)], evening.offered()) == ("booked", [])


def test_a_guess_for_the_row_that_the_user_has_edited_is_no_row_of_the_sale() -> None:
    """Nothing else is left of the sale: what was bought back rests on no trade."""
    evening = Evening(trade(1, 1_000, "buy", 2, 200), trade(2, 1_000, "buy", 5, 500, house=117))
    needs = evening.sale(50, 5, 500)
    key = evening.to_merchant(DAY, 11)
    evening.book()
    evening.edit(evening.only("sell").trade_id, qty=1)  # 4 units of its guess are left over
    evening.edit(evening.only("vendor_sell", house_id=111).trade_id, qty=6)
    evening.bought_back(2 * DAY, key, 5)
    evening.book()
    assert evening.records(evening.only("move", qty=4)) == [record_of(key)]
    assert evening.world.decisions == dict.fromkeys((record_of(needs), record_of(key)), "booked")


def test_a_guess_that_the_user_edits_is_no_part_of_the_sale_that_needs_it() -> None:
    evening = Evening(trade(1, 0, "buy", 5, 500), trade(2, 0, "buy", 5, 500, house=117))
    evening.to_merchant(DAY, 10)
    evening.book()
    evening.edit(evening.only("vendor_sell", house_id=111).trade_id, total=100)
    evening.sale(HOUR, 2, 200)  # the edited row lacks two now, and Blackwater has them
    evening.book()
    assert evening.only("vendor_sell", house_id=117).qty == 3
    evening.edit(evening.only("move").trade_id, note="mine")
    before = evening.ledger()
    evening.book()
    assert evening.ledger() == before


def test_a_line_that_reads_otherwise_now_is_made_again_from_what_it_says() -> None:
    """A craft during the visit whose product nobody knew: two were not sold, but bought."""
    evening = Evening(trade(1, 0, "buy", 5, 500))
    record = record_of(evening.to_merchant(60, 2))
    evening.sale(200, 7, 900)
    evening.book()
    first, sale = evening.picture(), evening.sold.pop(record)
    evening.bought.append(ShopBuy(record, ALDA, 111, T0 + 50, CLOTH, 2, 20))
    evening.book()
    assert evening.ledger()[1:] == [(50, "buy", 111, 2, 20), (200, "sell", 111, 7, 900)]
    evening.bought.clear()
    evening.sold[record] = sale
    evening.book()
    assert evening.picture() == first


def test_a_line_of_buying_back_that_was_left_stays_so_when_the_sale_is_made_again() -> None:
    evening = Evening(trade(1, 0, "buy", 5, 500))
    key = evening.to_merchant(200, 5)
    evening.book()
    back = evening.bought_back(300, key, 2)
    evening.book({f"correction:{back}": LEAVE})
    evening.sale(100, 2, 200)
    evening.book()
    assert evening.only("vendor_sell").qty == 3
    assert (evening.world.decisions[back], evening.offered()) == ("left", [])


@pytest.mark.parametrize(
    ("edited", "units", "rest"),
    [
        ({111: 1}, 9, []),
        ({111: 1}, 8, [(111, 1)]),
        ({117: 3}, 3, [(111, 2), (117, 4)]),
        ({117: 5}, 3, [(117, 2), (111, 2)]),
        ({111: 1, 117: 3}, 3, [(111, 1)]),
    ],
)
def test_all_of_the_row_that_the_user_has_edited_was_bought_back(
    edited: dict[int, int], units: int, rest: list[tuple[int, int]]
) -> None:
    """9 were sold, 2 of them from Alliance. With his row goes what he has said about it, and one
    booking is enough."""
    evening = Evening(trade(1, 0, "buy", 2, 200), trade(2, 0, "buy", 7, 700, house=117))
    key = evening.to_merchant(DAY, 9)
    evening.book()
    for house, qty in edited.items():
        evening.edit(evening.only("vendor_sell", house_id=house).trade_id, qty=qty)
    back = evening.bought_back(2 * DAY, key, units)
    evening.book()
    assert [(row[2], row[3]) for row in evening.ledger() if row[1] == "vendor_sell"] == rest
    booked = dict.fromkeys((record_of(key), back), "booked") if rest else {}
    assert (evening.world.decisions, evening.offered()) == (booked, [])
    had = evening.picture()
    evening.book({})
    assert evening.picture() == had


def test_one_line_bought_back_units_of_two_sales() -> None:
    """Nothing is left of the later one, of which the user has edited the row. The other one is
    made again, and the line counts for it all the same."""
    evening = Evening(trade(1, 0, "buy", 9, 900))
    first, second = evening.to_merchant(100, 5), evening.to_merchant(200, 3)
    evening.book()
    evening.edit(evening.only("vendor_sell", qty=3).trade_id, qty=2)
    back = evening.bought_back(300, second, 3)
    evening.sold[record_of(first)].back.append(ShopBack(back, 1, True))
    evening.book()
    assert evening.ledger()[1:] == [(100, "vendor_sell", 111, 4, 100)]
    assert evening.world.decisions == {record_of(first): "booked", back: "booked"}
    assert evening.offered() == []


def shared_line(evening: Evening, hand: Hand | None = None) -> tuple[str, str, str]:
    """5 and 3 cloth were sold to a merchant, and only the 3 are booked. Then one line bought 6
    back: the 3 and 3 of the 5. Returns the keys of the open sale and of the correction, and the
    line. `hand`: the trade logged by hand that is the sale of 3."""
    first, second = evening.to_merchant(100, 5), evening.to_merchant(200, 3, hand=hand)
    evening.book({second: BOOK})
    line = evening.bought_back(300, second, 3)
    evening.sold[record_of(first)].back.append(ShopBack(line, 3, True))
    assert evening.offered() == [f"correction:{line}", first]
    return first, f"correction:{line}", line


@pytest.mark.parametrize(
    ("sale", "correction", "rows", "decision"),
    [
        (BOOK, BOOK, [(100, "vendor_sell", 111, 2, 50)], "booked"),
        (LEAVE, BOOK, [], None),  # nothing is left of the booked sale, so its records are open
        (LEAVE, LEAVE, [(200, "vendor_sell", 111, 3, 75)], "left"),
    ],
)
def test_one_line_bought_back_units_of_an_open_sale_and_of_a_booked_one(
    sale: Answer, correction: Answer, rows: list[tuple[int, str, int, int, int]], decision: Any
) -> None:
    evening = Evening(trade(1, 0, "buy", 9, 900))
    first, second, line = shared_line(evening)
    evening.book({first: sale, second: correction})
    assert evening.ledger()[1:] == rows
    assert evening.world.decisions.get(line) == decision


def test_what_has_no_answer_stays_open_when_the_other_entry_of_the_same_line_is_left_out() -> None:
    evening = Evening(trade(1, 0, "buy", 9, 900))
    sale, correction, line = shared_line(evening)
    evening.book({correction: LEAVE})
    assert (evening.offered(), evening.world.decisions[line]) == ([sale], "left")
    evening = Evening(trade(1, 0, "buy", 9, 900))
    sale, correction, line = shared_line(evening)
    evening.book({sale: LEAVE})
    assert evening.offered() == [correction]
    assert evening.world.decisions[record_of(sale)] == "left"
    evening.book({correction: LEAVE})
    assert (evening.offered(), evening.world.decisions[line]) == ([], "left")


@pytest.mark.parametrize("answer", [LEAVE, None])
@pytest.mark.parametrize("logged", [True, False])
def test_a_correction_is_booked_with_the_sale_of_the_same_line_or_neither_of_them(
    answer: Answer | None, logged: bool
) -> None:
    """The line has one decision. The tool would take the 3 units from its own row all the same,
    and one logged by hand would keep them for good, because nothing is listed any more."""
    evening = Evening(trade(1, 0, "buy", 9, 900), trade(2, 210, "vendor_sell", 3, 75))
    if not logged:
        evening.delete(2)
    sale, correction, _ = shared_line(evening, hand=Hand((2,), "take") if logged else None)
    answers = {sale: BOOK} | ({correction: answer} if answer else {})
    assert wrong(evening, **answers) == (
        correction,
        "book it together with the sale of the same goods, or neither of them",
    )
    assert evening.review().first  # the page ticks both of them


@pytest.mark.parametrize("answer", [LEAVE, None])
def test_a_correction_that_the_page_does_not_tick_may_wait(answer: Answer | None) -> None:
    """Else the page could not say what a booking of all that is ticked writes."""
    evening = Evening(trade(1, 0, "buy", 9, 900))
    first, second = evening.to_merchant(100, 5), evening.to_merchant(200, 3)
    evening.book({second: BOOK})
    line = evening.bought_back(300, second, 3, sure=False)
    evening.sold[record_of(first)].back.append(ShopBack(line, 3, True))
    correction = f"correction:{line}"
    assert [p.key for p in evening.review().found.proposals if not p.ticked] == [correction]
    evening.book({first: BOOK} | ({correction: answer} if answer else {}))
    assert evening.ledger()[1:] == [(100, "vendor_sell", 111, 2, 50)]


def test_what_two_entries_share_is_booked_as_soon_as_one_of_them_is() -> None:
    evening = Evening(trade(1, 0, "buy", 9, 900))
    first, second = evening.to_merchant(100, 5), evening.to_merchant(200, 5)
    line = evening.bought_back(300, second, 2)
    evening.sold[record_of(first)].back.append(ShopBack(line, 1, True))
    evening.book({first: BOOK, second: LEAVE})
    assert evening.ledger()[1:] == [(100, "vendor_sell", 111, 4, 100)]
    assert evening.world.decisions[line] == "booked"


@pytest.mark.parametrize(("held", "units"), [(9, 5), (3, 3)])
def test_what_was_bought_back_belongs_to_a_sale_that_comes_with_a_later_upload(
    held: int, units: int
) -> None:
    """The first sale has its 5 units again and the line is open, but only when that changes a
    row. The later sale is offered without the 2 units in any case."""
    evening = Evening(trade(1, 0, "buy", held, 900))
    first = evening.to_merchant(100, 5)
    back = evening.bought_back(300, first, 2)
    evening.book()
    assert evening.only("vendor_sell").qty == 3
    second = evening.to_merchant(200, 4)
    lines = evening.sold[record_of(first)].back
    evening.sold[record_of(second)].back.append(lines.pop())
    evening.book({})
    assert evening.only("vendor_sell").qty == units
    moved = units == 5
    booked = [record_of(first)] if moved else [record_of(first), back]
    assert evening.records(evening.only("vendor_sell")) == booked
    assert evening.world.decisions == dict.fromkeys(booked, "booked")
    (p,) = evening.review().found.proposals
    assert (p.key, p.rows[0].qty) == (second, 2)
    assert p.records == ([record_of(second), back] if moved else [record_of(second)])


def test_a_sale_to_a_merchant_gives_way_to_what_was_logged_by_hand_since() -> None:
    evening = Evening(trade(1, 0, "buy", 6, 600))
    evening.to_merchant(DAY, 10)
    first = evening.book()
    evening.log(trade(50, DAY // 2, "buy", 4, 400), trade(51, 2 * DAY, "sell", 4, 900, cut=45))
    evening.purchase(5 * DAY, 5, 500, sku=LEATHER)
    evening.book()
    assert evening.only("vendor_sell").qty == 6
    evening.undo(first)
    assert [row[1] for row in evening.ledger()] == ["buy", "buy", "sell", "buy"]
    evening.book()
    assert evening.only("vendor_sell").qty == 6


# --- missing units (3.8) -------------------------------------------------------------------


def test_a_sale_of_12_with_5_held_at_home_and_4_on_blackwater() -> None:
    evening = Evening(trade(1, 0, "buy", 5, 500), trade(2, 60, "buy", 4, 360, house=117))
    evening.sale(HOUR, 12, 2_400, 120)
    evening.book()
    assert evening.ledger()[2:] == [
        (HOUR - 1, "move", 117, 4, 0),
        (HOUR - 1, "adjust", 111, 3, 0),
        (HOUR, "sell", 111, 12, 2_400),
    ]
    assert evening.world.profits() == [450, 400, 570]


def test_a_craft_of_20_cloth_with_12_held() -> None:
    evening = Evening(trade(1, 0, "buy", 12, 2_400))
    evening.craft(100, {CLOTH: 20}, BOLT, 2)
    evening.book()
    assert evening.world.rows("adjust") == [("adjust", 111, CLOTH, 8, 0, 0)]
    assert evening.world.held() == {(111, BOLT): (2, 2_400)}


def test_a_sale_is_booked_and_the_next_day_its_purchase() -> None:
    evening = Evening()
    evening.sale(5_000, 10, 20_000, 1_000)
    evening.book()
    assert evening.world.rows() == [
        ("adjust", 111, CLOTH, 10, 0, 0),
        ("sell", 111, CLOTH, 10, 20_000, 1_000),
    ]
    evening.purchase(50, 10, 15_000)
    evening.book()
    assert (evening.world.held(), evening.world.profits()) == ({}, [4_000])


def test_a_horde_character_sells_what_an_alliance_character_does_not_hold() -> None:
    evening = Evening(trade(1, 0, "buy", 10, 1_000))
    evening.sale(5_000, 10, 15_000, 750, house=114, guid=ORK)
    evening.book()
    assert evening.world.held() == {(111, CLOTH): (10, 1_000)}
    assert evening.world.profits() == [14_250]


def test_two_factions_share_what_is_held_on_blackwater_in_the_order_of_time() -> None:
    """Held are 5 on Alliance, 3 on Horde and 4 on Blackwater. The later sale gets what the earlier
    one leaves of the 4, also when that one is booked last."""
    held = [trade(1, 0, "buy", 5, 500), trade(2, 0, "buy", 3, 270, house=114)]
    evening = Evening(*held, trade(3, 0, "buy", 4, 360, house=117))

    def guesses() -> list[tuple[int, str, int, int, int]]:
        return [row for row in evening.ledger() if row[1] in ("move", "adjust")]

    evening.sale(1_000, 6, 1_200, 60, house=114, guid=ORK)
    evening.book()
    evening.sale(2_000, 7, 1_400, 70)
    evening.book()
    move, rest = (999, "move", 117, 3, 0), (1_999, "move", 117, 1, 0)
    assert guesses() == [move, rest, (1_999, "adjust", 111, 1, 0)]
    before = evening.picture()
    evening.sale(500, 7, 700, 35)
    number = evening.book()
    assert guesses() == [
        (499, "move", 117, 2, 0),
        (999, "move", 117, 2, 0),
        (999, "adjust", 114, 1, 0),
        (1_999, "adjust", 111, 7, 0),
    ]
    evening.undo(number)
    assert evening.picture() == before


@pytest.mark.parametrize(
    ("costs", "profit", "source"),
    [({}, 47 * GOLD + 5_000, GUESS), ({(111, CLOTH): 2_000}, 7 * GOLD + 5_000, "form")],
)
def test_200_from_before_the_addon_sold_for_50_gold(
    costs: dict[tuple[int, int], int], profit: int, source: str
) -> None:
    evening = Evening()
    evening.sale(5_000, 200, 50 * GOLD, 25_000)
    evening.book(costs=costs)
    assert evening.world.profits() == [profit]
    assert evening.only("adjust").source == source


def test_units_that_cost_nothing_have_no_strategy_and_a_craft_of_them_is_a_craft() -> None:
    evening = Evening()
    evening.sale(100, 5, 500)
    evening.craft(200, {CLOTH: 5}, BAG, 1)
    evening.sale(300, 1, 900, sku=BAG)
    evening.book()
    sold = core.replay(evening.world.trades.values()).realized
    assert [(r.strategy, r.profit) for r in sold] == [(None, 500), ("craft", 900)]


def test_goods_of_a_merchant_are_booked_for_the_craft_that_needs_them() -> None:
    evening = Evening()
    visit = evening.from_merchant(-60, 20, 200)
    evening.craft(100, {THREAD: 3}, BOLT, 1)
    assert evening.review().found.bought[0].record == visit
    evening.book()
    assert evening.ledger()[0] == (-60, "buy", 111, 20, 200)
    assert evening.world.held() == {(111, THREAD): (17, 170), (111, BOLT): (1, 30)}
    assert evening.records(evening.only("buy")) == [visit]
    assert set(evening.world.decisions.values()) == {"booked"}


def test_the_rows_that_are_made_again_keep_the_number_and_the_time_of_their_booking() -> None:
    evening = Evening(trade(1, 0, "buy", 5, 500))
    evening.to_merchant(100, 5)
    evening.from_merchant(200, 5, 50, sku=CLOTH)
    evening.sale(300, 8, 800)
    assert evening.book() == 1
    old = {(k.record_id, k.booking, k.booked_at) for k in evening.world.links}
    evening.purchase(50, 1, 90)  # one unit less is missing
    assert evening.book(now=NOW + HOUR) == 2
    assert evening.ledger()[-3:] == [
        (200, "buy", 111, 5, 50),
        (299, "adjust", 111, 2, 0),
        (300, "sell", 111, 8, 800),
    ]
    links = {(k.record_id, k.booking, k.booked_at) for k in evening.world.links}
    assert old < links
    assert {(booking, at) for _, booking, at in links - old} == {
        (2, datetime.fromtimestamp(NOW + HOUR, UTC))
    }
    guess = evening.only("adjust").trade_id
    assert [k.booking for k in evening.world.links if k.trade_id == guess] == [1]


def test_goods_of_a_merchant_keep_their_number_when_another_booking_needs_them_now() -> None:
    evening = Evening()
    visit = evening.from_merchant(100, 9, 90, sku=CLOTH)
    evening.sale(300, 4, 400)
    evening.book()
    evening.sale(200, 4, 400)
    evening.book()
    assert [k.booking for k in evening.world.links if k.record_id == visit] == [1]


def test_goods_of_a_merchant_stay_when_the_booking_that_needed_them_first_is_undone() -> None:
    evening = Evening()
    evening.from_merchant(100, 9, 90, sku=CLOTH)
    evening.sale(300, 4, 400)
    evening.book()
    evening.sale(200, 4, 500)
    evening.book()
    evening.delete(evening.only("sell", total=400).trade_id)
    evening.book()
    trades = dict(evening.world.trades)
    evening.undo(1)
    assert evening.world.trades == trades


def test_two_equal_purchases_at_merchants_are_told_apart() -> None:
    evening = Evening()
    first = evening.from_merchant(100, 5, 50, sku=CLOTH)
    evening.sale(300, 5, 500)
    evening.book()
    evening.from_merchant(100, 5, 50, sku=CLOTH)
    evening.bought.reverse()  # it comes first when the rows are made again
    evening.book()
    assert evening.records(evening.only("buy")) == [first]
    assert evening.world.decisions.keys() == {k.record_id for k in evening.world.links}


def test_goods_of_a_merchant_that_nothing_needs_any_more_are_open_again() -> None:
    evening = Evening()
    visit = evening.from_merchant(-60, 20, 200)
    evening.craft(100, {THREAD: 3}, BOLT, 1)
    evening.book()
    assert evening.world.decisions[visit] == "booked"
    evening.purchase(50, 3, 45, sku=THREAD)
    evening.book()
    assert evening.world.held() == {(111, BOLT): (1, 45)}
    assert visit not in evening.world.decisions
    assert all(k.record_id != visit for k in evening.world.links)


def test_a_purchase_that_looks_like_the_goods_of_a_merchant_takes_their_place() -> None:
    evening = Evening()
    evening.from_merchant(100, 5, 50, sku=CLOTH)
    evening.sale(300, 5, 900)
    evening.book()
    key = evening.purchase(100, 5, 50)
    evening.book()
    assert evening.records(evening.only("buy")) == [record_of(key)]


def test_an_item_of_which_nothing_changes_keeps_its_rows() -> None:
    evening = Evening(trade(1, 0, "buy", 5, 500))
    evening.to_merchant(100, 3)
    evening.from_merchant(150, 2, 20, sku=CLOTH)
    evening.from_merchant(160, 5, 50, sku=THREAD)  # nothing uses it
    evening.sale(200, 9, 900)
    evening.book()
    trades, links = dict(evening.world.trades), list(evening.world.links)
    assert {t.side for t in trades.values()} == {"buy", "vendor_sell", "adjust", "sell"}
    assert booking.book(evening.review(), NOTHING) == LedgerChange()
    evening.purchase(300, 5, 500, sku=LEATHER)
    evening.book()
    assert evening.world.trades.items() > trades.items()
    assert evening.world.links[: len(links)] == links


@pytest.mark.parametrize(
    ("fields", "t", "house", "qty"),
    [
        ({"qty": 7}, 200, 111, 7),
        ({"ts": datetime.fromtimestamp(T0 + 260, UTC)}, 260, 111, 10),
        ({"house_id": 117}, 200, 117, 10),
    ],
)
def test_a_guess_follows_the_sale_that_the_user_edits(
    fields: dict[str, Any], t: int, house: int, qty: int
) -> None:
    evening = Evening()
    evening.sale(200, 10, 1_000)
    evening.book()
    evening.edit(evening.only("sell").trade_id, **fields)
    evening.book()
    assert evening.ledger() == [(t - 1, "adjust", house, qty, 0), (t, "sell", house, qty, 1_000)]


def test_a_move_follows_the_sale_that_the_user_edits_to_the_other_faction() -> None:
    evening = Evening(trade(1, 0, "buy", 10, 500, house=117))
    evening.sale(200, 10, 1_000)
    evening.book()
    assert evening.only("move").to_house == 111
    evening.edit(evening.only("sell").trade_id, house_id=114)
    evening.book()
    assert evening.only("move").to_house == 114


def test_a_reagent_of_the_vendor_list_follows_its_list_price() -> None:
    evening = Evening()
    evening.craft(100, {THREAD: 3}, BOLT, 1)
    evening.book()
    assert evening.only("buy").total == 30
    evening.world.catalogue = replace(evening.world.catalogue, vendor_prices={THREAD: 12})
    evening.book()
    assert evening.only("buy").total == 36


def test_of_two_guesses_that_look_alike_one_goes_with_its_sale() -> None:
    evening = Evening()
    evening.sale(200, 5, 500)
    evening.sale(200, 5, 600)
    evening.book()
    assert evening.ledger()[:2] == [(199, "adjust", 111, 5, 0)] * 2
    evening.delete(evening.only("sell", total=600).trade_id)
    evening.book()
    assert evening.ledger() == [(199, "adjust", 111, 5, 0), (200, "sell", 111, 5, 500)]


def test_a_trade_logged_by_hand_keeps_the_units_that_a_guess_had_left_over() -> None:
    evening = Evening()
    evening.sale(100, 5, 500)
    evening.book()
    evening.edit(evening.only("sell").trade_id, qty=3, total=300)
    evening.log(trade(50, 200, "sell", 2, 180))
    evening.book()
    assert evening.ledger() == [
        (99, "adjust", 111, 3, 0),
        (100, "sell", 111, 3, 300),
        (199, "adjust", 111, 2, 0),
        (200, "sell", 111, 2, 180),
    ]
    kept = evening.sale(150, 2, 190, hand=Hand((50,), "mine"))
    before = evening.picture()
    number = evening.book()
    assert evening.records(evening.only("adjust", qty=2)) == [record_of(kept)]
    evening.undo(number)
    assert evening.picture() == before
    evening.purchase(50, 5, 250)
    evening.book()
    assert (evening.world.held(), evening.world.rows("adjust")) == ({}, [])


def test_a_trade_logged_by_hand_keeps_the_goods_of_a_merchant_that_it_lives_on() -> None:
    """The auction on Blackwater needed one of four, he sold the others. A merchant gets no more
    of them, though without any sale to one there would have been cloth on Alliance too."""
    evening = Evening(trade(1, 0, "buy", 5, 500))
    evening.from_merchant(100, 4, 40, sku=CLOTH)
    evening.to_merchant(500, 5)
    evening.sale(950, 1, 90, house=117)
    evening.book()
    evening.log(trade(50, 960, "sell", 3, 270, house=117))
    evening.to_merchant(400, 3)
    evening.book()
    assert evening.ledger() == [
        (0, "buy", 111, 5, 500),
        (100, "buy", 117, 4, 40),
        (400, "vendor_sell", 111, 3, 75),
        (500, "vendor_sell", 111, 2, 50),
        (950, "sell", 117, 1, 90),
        (960, "sell", 117, 3, 270),
    ]


@pytest.mark.parametrize("side", ["sell", "vendor_sell"])
def test_a_booking_of_nothing_is_not_refused(side: Any) -> None:
    """The purchase that the user logged since leaves goods of a merchant without a use, and with
    them go the units that another trade of his has sold. That is no matter of the cloth on
    Alliance."""
    evening = Evening(trade(1, 0, "buy", 5, 500))
    evening.to_merchant(300, 5)
    evening.from_merchant(100, 3, 30, sku=CLOTH, guid=ORK)
    evening.to_merchant(400, 1, guid=ORK)
    evening.sale(900, 1, 90, house=117, guid=ORK)
    evening.book()
    evening.log(trade(50, 500, "buy", 5, 250, house=114), trade(51, 800, side, 1, 50, house=117))
    evening.book({})
    assert evening.ledger() == [
        (0, "buy", 111, 5, 500),
        (300, "vendor_sell", 111, 5, 125),
        (500, "buy", 114, 5, 250),
        (799, "adjust", 117, 1, 0),
        (800, side, 117, 1, 50),
        (899, "move", 114, 1, 0),
        (900, "sell", 117, 1, 90),
    ]


def test_a_new_entry_that_takes_what_a_trade_logged_by_hand_needs_is_refused() -> None:
    """Had nothing been sold to the merchant, the auction on Alliance would have got all cloth of
    Blackwater instead of that from the other merchant. This does not count: nothing is wrong
    with the ledger of today."""
    held = trade(1, 0, "buy", 10, 500), trade(2, 50, "buy", 5, 250, house=117)
    evening = Evening(*held, trade(3, 300, "sell", 5, 900, house=117), home_house=114)
    evening.from_merchant(60, 8, 80, sku=CLOTH)
    evening.to_merchant(100, 3)
    evening.sale(200, 15, 1_350)
    evening.book()
    assert evening.world.rows("move", "adjust") == []
    evening.sale(250, 2, 180, house=114, guid=ORK)
    with pytest.raises(LedgerError, match="a trade logged by hand would lack 5 units") as error:
        evening.book()
    assert error.value.trade_id == 3


@pytest.mark.parametrize("typed", [True, False])
def test_what_the_user_says_about_units_without_a_purchase_stays(typed: bool) -> None:
    """A cost that he typed, or a guess that he edited in the trade log."""
    evening = Evening()
    evening.sale(5_000, 10, 20_000)
    evening.book(costs={(111, CLOTH): 50} if typed else {})
    if not typed:
        evening.edit(evening.only("adjust").trade_id, total=500)
    evening.purchase(50, 10, 15_000)
    evening.book()
    assert evening.world.rows("adjust") == [("adjust", 111, CLOTH, 10, 500, 0)]
    assert evening.world.held() == {(111, CLOTH): (10, 500)}


def test_goods_of_a_merchant_that_the_user_has_edited_stay_and_are_not_used_again() -> None:
    evening = Evening()
    evening.from_merchant(0, 5, 50)
    evening.craft(100, {THREAD: 3}, BOLT, 1)
    evening.book()
    evening.edit(evening.only("buy").trade_id, qty=4, total=40)
    evening.craft(200, {THREAD: 3}, BOLT, 1)
    evening.book()
    bought = [(t.qty, t.total, t.source) for t in evening.world.trades.values() if t.side == "buy"]
    assert bought == [(4, 40, "form"), (2, 20, GUESS)]


def test_when_the_user_has_deleted_the_records_the_guesses_stay() -> None:
    evening = Evening(trade(1, 0, "buy", 9, 900, house=117))
    evening.sale(8_000, 3, 6_000, house=111)
    evening.book()
    had = evening.ledger()
    assert had[1] == (7_999, "move", 117, 3, 0)
    evening.world.delete_data()
    evening.plays = {ALDA: Play(DAY, prev=evening.plays[ALDA])}
    evening.entries = []
    evening.log(trade(90, 10, "buy", 3, 300))  # the sale needs no move any more
    evening.purchase(DAY, 1, 50)
    evening.book()
    assert [row for row in evening.ledger() if row[1] != "buy"] == had[1:]


@pytest.mark.parametrize(("since", "gone"), [(4_999, {1}), (5_000, set())])
def test_a_guess_from_before_the_time_of_the_records_stays(since: int, gone: set[int]) -> None:
    evening = Evening()
    evening.sale(5_000, 10, 20_000)
    evening.book()
    evening.purchase(50, 10, 15_000)
    source = evening.world.source(since=T0 + since)
    opened = booking.review(source, evening.found(source))
    change = booking.book(opened, booking.defaults(opened.found))
    assert (len(change.rows), change.delete) == (1, gone)


# --- trades logged by hand (3.9) -----------------------------------------------------------


def test_10_planned_at_1000_each_and_7_and_3_bought() -> None:
    planned = trade(1, 30, "buy", 10, 10_000, opp_id=77, strategy="dip", note="plan")
    evening = Evening(planned)
    rows = [Row(T0 + 102, 111, CLOTH, "buy", 7, 6_650), Row(T0 + 142, 111, CLOTH, "buy", 3, 2_940)]
    records = [evening.plays[ALDA].buy(t, n, m) for t, n, m in ((100, 7, 6_650), (140, 3, 2_940))]
    evening.offer("purchase", records[0], *rows, records=records, hand=Hand((1,), "take"))
    evening.book()
    assert evening.world.trades == {
        1: replace(planned, ts=datetime.fromtimestamp(T0 + 102, UTC), total=9_590, unit_price=959)
    }
    assert evening.world.decisions == dict.fromkeys(records, "booked")
    assert [(k.record_id, k.before) for k in evening.world.links] == [
        (
            r,
            {
                "ts": "2026-12-28T18:00:30+00:00",
                "qty": 10,
                "unit_price": 1_000,
                "total": 10_000,
                "cut": 0,
            },
        )
        for r in records
    ]


def test_two_trades_share_the_money_of_one_letter() -> None:
    evening = Evening(
        trade(9, -HOUR, "buy", 20, 200),
        trade(1, 2 * DAY + 60, "sell", 8, 700),
        trade(2, 2 * DAY + 90, "sell", 12, 1_300),
    )
    evening.sale(9_000, 20, 2_000, 100, hand=Hand((1, 2), "take"))
    evening.book()
    assert evening.world.rows("sell") == [
        ("sell", 111, CLOTH, 8, 800, 40),
        ("sell", 111, CLOTH, 12, 1_200, 60),
    ]
    assert [row[0] for row in evening.ledger()[1:]] == [9_000, 9_000]


def test_the_odd_copper_goes_to_one_of_two_equal_trades() -> None:
    sales = [trade(i, 60, "sell", 10, 700) for i in (1, 2)]
    evening = Evening(trade(9, -HOUR, "buy", 20, 200), *sales)
    evening.sale(9_000, 20, 2_001, 101, hand=Hand((1, 2), "take"))
    evening.book()
    assert evening.world.rows("sell") == [
        ("sell", 111, CLOTH, 10, 1_001, 51),
        ("sell", 111, CLOTH, 10, 1_000, 50),
    ]


@pytest.mark.parametrize(
    ("how", "buys"),
    [("take", [(10, 9_590)]), ("mine", [(12, 12_000)]), ("both", [(10, 9_590), (12, 12_000)])],
)
def test_12_were_logged_and_10_bought(how: HandAnswer, buys: list[tuple[int, int]]) -> None:
    evening = Evening(trade(1, 120, "buy", 12, 12_000))
    key = evening.purchase(100, 10, 9_590, hand=Hand((1,), None))
    assert booking.defaults(evening.review().found).answers == {}
    evening.book({key: Answer("book", hand=how)})
    assert evening.world.rows() == [("buy", 111, CLOTH, qty, total, 0) for qty, total in buys]
    assert evening.offered() == []


def test_a_trade_that_was_only_kept_does_not_change() -> None:
    mine = trade(1, 120, "buy", 12, 12_000, note="mine")
    evening = Evening(mine)
    key = evening.purchase(100, 10, 9_590, hand=Hand((1,), None))
    evening.book({key: Answer("book", hand="mine")})
    assert evening.world.trades == {1: mine}
    assert [(k.record_id, k.before) for k in evening.world.links] == [(record_of(key), {})]
    assert evening.world.decisions == {record_of(key): "booked"}


@pytest.mark.parametrize(("named", "changed"), [(None, 1), (1, 1), (2, 2)])
def test_the_answer_names_one_of_several_trades(named: int | None, changed: int) -> None:
    evening = Evening(trade(1, 120, "buy", 12, 12_000), trade(2, 130, "buy", 13, 13_000))
    key = evening.purchase(100, 10, 9_590, hand=Hand((1, 2), None))
    evening.book({key: Answer("book", hand="take", trade=named)})
    assert [i for i, t in evening.world.trades.items() if t.qty == 10] == [changed]


def test_a_trade_that_is_taken_and_now_lacks_units_gets_them() -> None:
    evening = Evening(trade(1, 0, "buy", 8, 800), trade(2, 200, "sell", 8, 900))
    key = evening.sale(100, 10, 1_000, 50, hand=Hand((2,), None))
    evening.book({key: Answer("book", hand="take")})
    assert evening.ledger() == [
        (0, "buy", 111, 8, 800),
        (99, "adjust", 111, 2, 0),
        (100, "sell", 111, 10, 1_000),
    ]


def test_a_trade_on_blackwater_belongs_to_the_character_of_its_entry() -> None:
    """The user is Alliance, and his Horde character made this sale: its cloth comes from there."""
    held = [trade(i, 0, "buy", 5, 50, house=house) for i, house in enumerate((111, 114, 117), 1)]
    evening = Evening(*held, trade(4, 200, "sell", 5, 900, house=117))
    key = evening.sale(100, 8, 1_000, house=117, guid=ORK, hand=Hand((4,), None))
    evening.book({key: Answer("book", hand="take")})
    assert evening.ledger()[3:] == [(99, "move", 114, 3, 0), (100, "sell", 117, 8, 1_000)]


def test_an_entry_whose_trades_others_have_taken_is_booked_beside_them() -> None:
    evening = Evening(trade(1, 120, "buy", 12, 12_000), trade(2, 130, "buy", 13, 13_000))
    either = Hand((1, 2), None)
    keys = [evening.purchase(100 + n, n, 900 * n, hand=either) for n in (1, 2, 3)]
    takes = [Answer("book", hand="take", trade=i) for i in (1, 2)]
    evening.book(dict(zip(keys, [*takes, BOOK], strict=True)))
    assert evening.world.rows() == [("buy", 111, CLOTH, n, 900 * n, 0) for n in (1, 2, 3)]


def test_five_letters_of_one_sale_that_was_logged_once() -> None:
    evening = Evening(trade(1, 0, "buy", 5, 50), trade(2, 900, "sell", 5, 500))
    keys = [evening.sale(100 + n, 1, 90, hand=Hand((2,), None)) for n in range(5)]
    evening.book({key: Answer("book", hand="mine") for key in keys})
    assert evening.world.rows("sell") == [("sell", 111, CLOTH, 5, 500, 0)]
    assert evening.records(evening.world.trades[2]) == [record_of(key) for key in keys]


def test_a_move_that_was_logged_with_a_purchase_changes_with_it() -> None:
    """Of all these only the last one has its second, item, units and house."""
    evening = Evening(
        trade(1, 120, "buy", 12, 12_000, house=117),
        trade(2, 0, "buy", 40, 400, house=117),
        trade(3, 0, "buy", 12, 120, house=117, sku=LEATHER),
        trade(4, 0, "buy", 12, 120),
        trade(5, 119, "move", 12, 0, house=117, to_house=111),
        trade(6, 120, "adjust", 12, 0, house=117),
        trade(7, 120, "move", 12, 0, house=117, to_house=111, sku=LEATHER),
        trade(8, 120, "move", 11, 0, house=117, to_house=111),
        trade(9, 120, "move", 12, 0, to_house=117),
        trade(10, 120, "move", 12, 0, house=117, to_house=111),
    )
    key = evening.purchase(100, 10, 9_590, house=117, hand=Hand((1,), None))
    evening.book({key: Answer("book", hand="take")})
    assert [row for row in evening.ledger() if row[0] == 100] == [
        (100, "buy", 117, 10, 9_590),
        (100, "move", 117, 10, 0),
    ]
    assert evening.records(evening.world.trades[10]) == [record_of(key)]
    assert {k.trade_id for k in evening.world.links} == {1, 10}


def test_a_move_in_the_second_of_a_sale_is_none_of_it() -> None:
    move = trade(3, 120, "move", 12, 0, house=117, to_house=111)
    evening = Evening(
        trade(1, 0, "buy", 24, 240, house=117), trade(2, 120, "sell", 12, 900, house=117), move
    )
    evening.sale(100, 10, 880, house=117, hand=Hand((2,), "take"))
    evening.book()
    assert (evening.only("sell").qty, evening.world.trades[3]) == (10, move)


@pytest.mark.parametrize("together", [True, False])
def test_two_equal_purchases_each_with_its_move(together: bool) -> None:
    buys = [trade(i, 120, "buy", 12, 12_000, house=117) for i in (1, 2)]
    evening = Evening(
        *buys,
        *(
            replace(t, trade_id=i, side="move", to_house=111)
            for i, t in ((3, buys[0]), (4, buys[1]))
        ),
    )
    evening.purchase(120, 12, 11_000, house=117, hand=Hand((1,), "take"))
    if not together:
        evening.book()
    evening.purchase(150, 12, 11_500, house=117, hand=Hand((2,), "take"))
    evening.book()
    assert [int(t.ts.timestamp()) - T0 for t in evening.world.trades.values()] == [120, 150] * 2


def test_ten_bags_logged_once_are_three_entries_of_the_addon() -> None:
    logged = [
        trade(1, 0, "buy", 40, 400),
        trade(2, 300, "craft_in", 40, 0, batch=1),
        trade(3, 300, "craft_out", 10, 0, sku=BAG, batch=1),
    ]
    evening = Evening(*logged)
    rows, records = [], []
    for t, n in ((100, 4), (150, 3), (200, 3)):
        record = evening.plays[ALDA].cast(t, 901, n)
        records.append(record)
        rows.append(Row(T0 + t, 111, CLOTH, "craft_in", 4 * n, 0, craft=record))
        rows.append(Row(T0 + t, 111, BAG, "craft_out", n, 0, craft=record))
    evening.offer("craft", records[0], *rows, records=records, hand=Hand((3,), "mine"))
    evening.book()
    assert evening.world.trades == {t.trade_id: t for t in logged}
    assert {(k.trade_id, k.record_id) for k in evening.world.links} == {
        (trade_id, r) for trade_id in (2, 3) for r in records
    }
    assert evening.world.source().by_hand == {1}


def test_an_item_that_the_user_searches_for_is_that_of_the_trade_he_names() -> None:
    evening = Evening(
        trade(1, -DAY, "buy", 2, 20_000, sku=SCALE), trade(2, 9_060, "sell", 1, 50_000, sku=SCALE)
    )
    key = evening.sale(
        8_000, 1, 50_000, 2_500, sku=None, questions=[asks("sku")], hand=Hand((2,), None)
    )
    evening.book({key: Answer("book", hand="take", trade=2)})
    assert evening.world.held() == {(111, SCALE): (1, 10_000)}
    assert evening.world.trades[2].cut == 2_500


# --- a plan (3.10) -------------------------------------------------------------------------


def test_a_purchase_follows_its_plan() -> None:
    evening = Evening()
    key = evening.purchase(100, 10, 9_590)
    evening.book({key: Answer("book", plan=Plan(77, "dip"))})
    t = evening.only("buy")
    assert (t.opp_id, t.strategy) == (77, "dip")


def across() -> Evening:
    """Ten were bought on Alliance, after a plan that sells them on Blackwater."""
    evening = Evening()
    key = evening.purchase(100, 10, 9_590)
    evening.book({key: Answer("book", plan=Plan(77, "route", 117))})
    return evening


def test_a_purchase_for_another_house_is_carried_there() -> None:
    """Else the advice on what is held would be that of the house where nobody wants to sell."""
    evening = across()
    assert evening.ledger() == [(100, "buy", 111, 10, 9_590), (100, "move", 111, 10, 0)]
    buy, move = evening.only("buy"), evening.only("move")
    assert (buy.opp_id, buy.strategy, buy.to_house) == (77, "route", None)
    assert (move.opp_id, move.strategy, move.to_house) == (None, "route", 117)
    assert (move.source, evening.records(move)) == ("addon", evening.records(buy))
    assert evening.world.held() == {(117, CLOTH): (10, 9_590)}


@pytest.mark.parametrize(("house", "back"), [(117, []), (111, [(199, "move", 117, 4, 0)])])
def test_what_was_carried_can_be_sold_in_either_house(house: int, back: list[object]) -> None:
    evening = across()
    evening.sale(200, 4, 6_000, house=house)
    evening.book()
    assert evening.ledger()[2:] == [*back, (200, "sell", house, 4, 6_000)]


@pytest.mark.parametrize(("units", "money"), [(3, 3_000), (-4, -3_836), (0, 10)])
def test_news_about_the_purchase_changes_the_move_too(units: int, money: int) -> None:
    evening = across()
    evening.corrects((evening.only("buy").trade_id, units, money))
    evening.book()
    assert evening.ledger() == [
        (100, "buy", 111, 10 + units, 9_590 + money),
        (100, "move", 111, 10 + units, 0),
    ]
    evening.undo(2)
    assert evening.ledger() == across().ledger()
    evening.undo(1)
    assert evening.world.trades == {}


def test_a_purchase_that_never_was_takes_its_move_along() -> None:
    evening = across()
    evening.corrects((evening.only("buy").trade_id, -10, -9_590))
    evening.book()
    assert evening.world.trades == {}


@pytest.mark.parametrize(
    ("held", "costs", "opp_id"),
    [(5, {}, 77), (4, {}, None), (4, {(111, CLOTH): 9}, 77), (4, {(111, CLOTH): 0}, None)],
)
def test_a_craft_of_units_that_cost_nothing_follows_no_plan(
    held: int, costs: dict[tuple[int, int], int], opp_id: int | None
) -> None:
    evening = Evening(trade(1, 0, "buy", held, 50))
    key = evening.craft(100, {CLOTH: 5, THREAD: 1}, BAG, 1)
    evening.book({key: Answer("book", plan=Plan(77, "craft"))}, costs=costs)
    made = evening.only("craft_out")
    assert (made.opp_id, made.strategy) == (opp_id, None)
    assert {t.opp_id for t in evening.world.trades.values() if t.side == "craft_in"} == {None}


# --- answers (4) ---------------------------------------------------------------------------


def test_what_the_page_ticks_is_booked_and_nothing_else() -> None:
    evening = Evening(trade(1, 0, "buy", 9, 90), trade(2, 100, "buy", 5, 50))
    ticked = [
        evening.purchase(100, 10, 9_590),
        evening.purchase(110, 5, 50, hand=Hand((2,), "take")),
    ]
    evening.sale(200, 1, 90, house=None, questions=[asks("house", 111, 117)])
    evening.sale(210, 1, 90, after=[ticked[0]])
    evening.sale(220, 1, 90, hand=Hand((1,), None))
    evening.sale(230, 1, 90, short=True)
    found = evening.review().found
    assert booking.defaults(found) == Request(dict.fromkeys(ticked, BOOK), {}, {}, False)


def test_an_entry_without_an_answer_stays_open() -> None:
    evening = Evening()
    first, second = evening.purchase(100, 10, 9_590), evening.purchase(200, 5, 4_700)
    evening.book({second: BOOK})
    assert evening.ledger() == [(200, "buy", 111, 5, 4_700)]
    assert evening.offered() == [first]


def test_what_was_left_is_not_asked_again() -> None:
    evening = Evening()
    key = evening.purchase(100, 10, 9_590)
    evening.book({key: LEAVE})
    assert (evening.ledger(), evening.world.links) == ([], [])
    assert evening.world.decisions == {record_of(key): "left"}
    assert evening.offered() == []


def test_the_answers_to_the_questions_are_written() -> None:
    evening = Evening()
    key = evening.sale(
        100, 1, 90, house=None, sku=None, questions=[asks("house", 111, 117), asks("sku", 2, 3)]
    )
    evening.book({key: Answer("book", house=117, sku=LEATHER)})
    assert evening.world.rows("sell") == [("sell", 117, LEATHER, 1, 90, 0)]


def test_the_house_that_is_asked_is_not_that_of_the_other_letter() -> None:
    """Two letters that were logged as one sale. They are another one after all."""
    evening = Evening(trade(1, 0, "buy", 9, 90), trade(2, 200, "sell", 3, 270))
    letters = [evening.plays[ALDA].sold(t + 60, t, n, 90 * n) for t, n in ((100, 1), (110, 2))]
    rows = [
        Row(T0 + 100, None, CLOTH, "sell", 1, 90),
        Row(T0 + 110, 111, CLOTH, "sell", 2, 180),
    ]
    key = evening.offer(
        "sale",
        letters[0],
        *rows,
        records=letters,
        questions=[asks("house", 111, 117)],
        hand=Hand((2,), "take"),
    )
    evening.book({key: Answer("book", hand="both", house=117)})
    assert evening.world.rows("sell") == [
        ("sell", 117, CLOTH, 1, 90, 0),
        ("sell", 111, CLOTH, 2, 180, 0),
        ("sell", 111, CLOTH, 3, 270, 0),
    ]


def wrong(evening: Evening, **answers: Answer) -> tuple[str, str]:
    """The key and the text of the error for these answers."""
    with pytest.raises(AnswerError) as error:
        booking.book(evening.review(), Request(answers, {}, {}, False))
    return error.value.key, str(error.value)


@pytest.mark.parametrize(
    ("fields", "answer", "text"),
    [
        ({"questions": ["house"]}, BOOK, "an answer is missing"),
        ({"questions": ["sku"]}, BOOK, "an answer is missing"),
        ({"questions": ["house", "sku"]}, Answer("book", house=111), "an answer is missing"),
        ({"hand": None}, BOOK, "an answer is missing"),
        ({"questions": ["house"], "hand": "take"}, Answer("book", hand="both"), "missing"),
        ({}, Answer("book", house=111), "this was not asked"),
        ({}, Answer("book", sku=CLOTH), "this was not asked"),
        ({"questions": ["house"]}, Answer("book", house=114), "this house cannot be chosen"),
        ({"questions": ["sku"]}, Answer("book", sku=THREAD), "this item cannot be chosen"),
        ({}, Answer("book", hand="take"), "this trade cannot be chosen"),
        ({}, Answer("book", hand="both"), "this trade cannot be chosen"),
        ({}, Answer("book", trade=1), "this trade cannot be chosen"),
        ({"hand": None}, Answer("book", hand="take", trade=3), "this trade cannot be chosen"),
        ({"hand": "take"}, Answer("book", trade=3), "this trade cannot be chosen"),
    ],
)
def test_an_answer_that_does_not_fit(fields: dict[str, Any], answer: Answer, text: str) -> None:
    evening = Evening(trade(1, 120, "sell", 1, 90), trade(9, 0, "buy", 9, 90))
    choices = {"house": (111, 117), "sku": (CLOTH, LEATHER)}
    questions = [asks(what, *choices[what]) for what in fields.get("questions", ())]
    hand = Hand((1,), fields["hand"]) if "hand" in fields else None
    key = evening.sale(100, 1, 90, questions=questions, hand=hand)
    named, said = wrong(evening, **{key: answer})
    assert named == key
    assert text in said


@pytest.mark.parametrize(
    "others", [[("take", 1)], [("take", 1), ("mine", 2)], [("mine", 1), ("mine", 2)]]
)
def test_an_entry_asks_as_long_as_one_of_its_trades_may_be_it(
    others: list[tuple[HandAnswer, int]],
) -> None:
    evening = Evening(trade(1, 120, "buy", 12, 12_000), trade(2, 130, "buy", 13, 13_000))
    either = Hand((1, 2), None)
    answers = {
        evening.purchase(100 + i, 5, 4_700, hand=either): Answer("book", hand=how, trade=i)
        for how, i in others
    }
    last = evening.purchase(110, 5, 4_700, hand=either)
    assert wrong(evening, **answers, **{last: BOOK}) == (last, "an answer is missing")


def test_an_answer_to_something_that_is_not_there() -> None:
    evening = Evening()
    key = evening.purchase(100, 10, 9_590)
    assert wrong(evening, **{"purchase:x": BOOK}) == ("purchase:x", "no such entry")
    evening.book()
    assert wrong(evening, **{key: BOOK}) == (key, "no such entry")
    assert wrong(evening, **{key: LEAVE}) == (key, "no such entry")


def test_an_item_that_is_searched_for_can_be_any() -> None:
    evening = Evening()
    key = evening.sale(100, 1, 90, sku=None, questions=[asks("sku")])
    evening.book({key: Answer("book", sku=SCALE)})
    assert evening.only("sell").sku_id == SCALE


def test_a_craft_logged_by_hand_is_not_taken_over() -> None:
    logged = trade(1, 0, "buy", 5, 50), trade(2, 300, "craft_in", 5, 0, batch=1)
    evening = Evening(*logged, trade(3, 300, "craft_out", 1, 0, sku=BAG, batch=1))
    key = evening.craft(100, {CLOTH: 5}, BAG, 2, hand=Hand((3,), None))
    assert wrong(evening, **{key: Answer("book", hand="take")}) == (
        key,
        "this trade cannot be chosen",
    )


@pytest.mark.parametrize(
    ("first", "second", "fits"),
    [
        ("take", "take", False),
        ("take", "mine", False),
        ("mine", "take", False),
        ("mine", "mine", True),
        ("take", "both", True),
    ],
)
def test_two_answers_about_one_trade(first: Any, second: Any, fits: bool) -> None:
    evening = Evening(trade(1, 120, "buy", 12, 12_000))
    keys = [evening.purchase(t, 5, 4_700, hand=Hand((1,), None)) for t in (100, 110)]
    answers = {
        key: Answer("book", hand=how) for key, how in zip(keys, (first, second), strict=True)
    }
    if fits:
        evening.book(answers)
    else:
        assert wrong(evening, **answers) == (keys[1], "two entries take the same trade")


def test_a_trade_can_be_taken_when_the_entry_that_it_fits_is_left_out() -> None:
    evening = Evening(trade(1, 120, "buy", 12, 12_000))
    fits = evening.purchase(100, 12, 11_000, hand=Hand((1,), "take"))
    other = evening.purchase(140, 10, 9_000, hand=Hand((1,), None))
    evening.book({fits: LEAVE, other: Answer("book", hand="take")})
    assert evening.ledger() == [(140, "buy", 111, 10, 9_000)]


@pytest.mark.parametrize("how", ["take", "mine"])
def test_a_trade_logged_by_hand_answers_the_questions(how: Any) -> None:
    evening = Evening(trade(1, 8_100, "buy", 5, 700, house=117))
    key = evening.purchase(
        8_000, 5, 500, house=None, questions=[asks("house", 111, 117)], hand=Hand((1,), None)
    )
    evening.book({key: Answer("book", hand=how, house=111)})  # and what is said beside it is idle
    assert [t.house_id for t in evening.world.trades.values()] == [117]


def test_another_trade_than_the_one_logged_by_hand_asks_for_its_house() -> None:
    evening = Evening(trade(1, 8_100, "buy", 5, 700, house=117))
    key = evening.purchase(
        8_000, 5, 500, house=None, questions=[asks("house", 111, 117)], hand=Hand((1,), "take")
    )
    assert evening.review().found.proposals[0].ticked
    assert wrong(evening, **{key: Answer("book", hand="both")})[1] == "an answer is missing"
    evening.book({key: Answer("book", hand="both", house=111)})
    assert evening.ledger() == [(8_000, "buy", 111, 5, 500), (8_100, "buy", 117, 5, 700)]


# --- the second copy of a record -----------------------------------------------------------


def copied(evening: Evening, key: str) -> str:
    """The second computer has seen the letter of this entry too; returns the record."""
    copy = evening.plays[ORK].sold(200, 100, 4, 400)
    evening.shares[copy] = record_of(key)
    evening.upload()
    return copy


@pytest.mark.parametrize(
    ("answer", "before"),
    [
        (Answer("book", hand="both"), None),
        (Answer("book", hand="mine"), {}),
        (Answer("book", hand="take"), {"qty": 5, "total": 480}),
        (LEAVE, None),
    ],
)
def test_the_second_copy_of_a_letter_gets_what_was_decided(
    answer: Answer, before: Mapping[str, int] | None
) -> None:
    evening = Evening(trade(1, 0, "buy", 9, 90), trade(2, 130, "sell", 5, 480))
    key = evening.sale(100, 4, 400, hand=Hand((2,), None))
    had = evening.picture()
    evening.book({key: answer})
    copy = copied(evening, key)
    evening.book({})
    decided = evening.world.decisions
    assert decided[copy] == decided[record_of(key)]
    links = {k.record_id: replace(k, record_id="") for k in evening.world.links}
    assert links.get(copy) == links.get(record_of(key))
    assert len(links) == (0 if answer is LEAVE else 2)
    for link in links.values():
        assert (link.before is None) == (before is None)
        assert (link.before or {}).items() >= (before or {}).items()
    evening.undo(1)
    assert evening.picture() == had or answer is LEAVE


def test_the_second_copy_of_a_letter_leaves_the_guesses_as_they_are() -> None:
    evening = Evening()
    key = evening.sale(100, 4, 400)
    evening.book()
    trades, copy = dict(evening.world.trades), copied(evening, key)
    evening.book()
    assert evening.world.trades == trades
    assert evening.records(evening.only("sell")) == [record_of(key), copy]
    assert evening.records(evening.only("adjust")) == [record_of(key)]


def test_a_correction_that_deletes_one_of_two_trades_rests_on_the_other() -> None:
    """Were it open again, it would be proposed for that one too. A second copy goes with it."""
    evening = Evening(trade(1, 200, "buy", 3, 300), trade(2, 210, "buy", 1, 100))
    key = evening.purchase(100, 4, 400, hand=Hand((1, 2), "take"))
    evening.book()
    copy = copied(evening, key)
    news = evening.corrects((2, -1, -100))
    evening.book()
    assert evening.ledger() == [(100, "buy", 111, 3, 300)]
    assert [(k.trade_id, k.record_id) for k in evening.world.links] == [
        (1, record_of(key)),
        (1, record_of(news)),
        (1, copy),
    ]
    assert evening.world.decisions[record_of(news)] == "booked"


def test_a_correction_may_rest_on_the_second_copy_itself() -> None:
    """330 cloth came in two letters. The laptop has seen the first one, and its file was booked
    before that of the computer at home, which has both."""
    evening = Evening()
    key = evening.purchase(100, 320, 6_913)
    evening.book()
    copy = copied(evening, key)
    record = evening.plays[ALDA].won(200, 100, 10, 217)
    evening.offer("correction", record, records=[copy, record], changes=[Correction(1, 10, 217)])
    before = evening.picture()
    number = evening.book()
    assert evening.ledger() == [(100, "buy", 111, 330, 7_130)]
    assert set(evening.records(evening.only("buy"))) == {record_of(key), copy, record}
    evening.undo(number)  # both letters are news again
    assert evening.picture() == before


@pytest.mark.parametrize("held", [6, 5])
def test_the_second_copy_is_linked_with_the_row_that_is_made_again(held: int) -> None:
    """Also when that row comes out as it was: of 10 sold, or of 8, only 6 were held."""
    evening = Evening(trade(1, 0, "buy", 6, 90))
    key = evening.to_merchant(100, 10)
    evening.book()
    back = evening.bought_back(300, key, 2)
    evening.shares[back] = record_of(key)
    evening.book({} if held == 6 else {evening.sale(50, 1, 90): BOOK})
    assert evening.records(evening.only("vendor_sell", qty=held)) == [record_of(key), back]
    assert (evening.world.decisions[back], evening.offered()) == ("booked", [])


# --- what the ledger refuses ---------------------------------------------------------------


def test_the_same_sale_twice_in_the_ledger_names_the_one_logged_by_hand() -> None:
    evening = Evening(trade(1, 0, "buy", 10, 600), trade(7, DAY, "sell", 10, 900))
    evening.sale(100, 10, 900)
    opened = evening.review()
    with pytest.raises(LedgerError, match="a trade logged by hand would lack 10 units") as error:
        booking.book(opened, booking.defaults(opened.found))
    assert error.value.trade_id == 7
    assert (opened.refused and opened.refused.trade_id, opened.first) == (7, None)


def test_a_purchase_that_is_taken_and_moves_behind_its_sale() -> None:
    evening = Evening(trade(1, 0, "buy", 10, 600), trade(2, 50, "sell", 10, 900))
    evening.purchase(100, 10, 600, hand=Hand((1,), "take"))
    opened = evening.review()
    assert opened.refused is not None
    assert opened.refused.trade_id == 2


def test_an_error_about_a_row_that_is_not_written_yet_names_no_trade() -> None:
    evening = Evening()
    key = evening.craft(100, {CLOTH: 1}, BAG, 1)
    evening.entries[0].rows[1], evening.entries[0].rows[0] = evening.entries[0].rows[:2]
    with pytest.raises(LedgerError, match="a crafted product needs its reagents first") as error:
        evening.book({key: BOOK})
    assert error.value.trade_id is None


def test_an_error_about_a_trade_of_the_ledger_names_it() -> None:
    evening = Evening(
        trade(1, 0, "buy", 5, 50),
        trade(2, 100, "craft_in", 5, 0, batch=1),
        trade(3, 100, "craft_out", 1, 0, sku=BAG, batch=1),
    )
    evening.craft(100, {CLOTH: 5}, BAG, 1, hand=Hand((3,), "mine"))
    evening.book()
    evening.corrects((2, -5, 0))
    with pytest.raises(LedgerError, match="a crafted product needs its reagents first") as error:
        evening.book()
    assert error.value.trade_id == 3


# --- the list (4) --------------------------------------------------------------------------


def test_what_a_booking_of_everything_would_write() -> None:
    evening = Evening()
    key = evening.sale(100, 4, 400)
    first = evening.review().first
    assert first is not None
    assert [(new.row.side, new.key, new.why) for new in first.rows] == [
        ("adjust", key, "unknown"),
        ("sell", key, ""),
    ]


def test_rev_changes_with_what_is_offered_and_with_nothing_else() -> None:
    def evening() -> Evening:
        out = Evening(trade(1, 0, "buy", 9, 90))
        out.plays[ALDA].look(600, gold=GOLD, bags=[(CLOTH, 9)])
        out.sale(100, 4, 400)
        out.purchase(300, 1, 50, sku=LEATHER)
        return out

    same = evening()
    rev = same.review().rev
    assert len(rev) == 16
    int(rev, 16)
    same.world.trades[1] = replace(same.world.trades[1], note="mine", unit_price=10)
    same.upload()  # the same file again
    assert same.review().rev == rev
    same.plays[ALDA].add(700, "notice", what=4)
    same.upload()
    assert same.review().rev == rev
    same.world.wallet = 5, T0 + 599  # before the look at the gold
    assert same.review().rev == rev

    def entry_changes(e: Evening) -> None:
        e.entries[0].rows[0] = replace(e.entries[0].rows[0], total=401)

    def entry_goes(e: Evening) -> None:
        e.book({e.entries[1].key: LEAVE})

    def stock_changes(e: Evening) -> None:
        e.world.trades[1] = trade(1, 0, "buy", 8, 90)

    def gold_changes(e: Evening) -> None:
        e.plays[ALDA].look(601, gold=GOLD + 1)
        e.upload()

    def gold_is_entered(e: Evening) -> None:
        e.book({}, wallet=True)

    revs = {rev}
    for change in (entry_changes, entry_goes, stock_changes, gold_changes, gold_is_entered):
        other = evening()
        change(other)
        revs.add(other.review().rev)
    assert len(revs) == 6


# --- what happens (4) ----------------------------------------------------------------------


def test_nothing_that_was_booked_is_offered_again() -> None:
    evening = Evening(trade(1, 0, "buy", 9, 90))
    evening.purchase(100, 10, 9_590)
    evening.sale(200, 4, 8_000, 400)
    evening.to_merchant(300, 3)
    evening.book()
    evening.upload()
    assert evening.offered() == []


@pytest.mark.parametrize("side", ["sell", "vendor_sell"])
def test_an_imported_trade_that_the_user_deleted_does_not_come_back(side: str) -> None:
    evening = Evening(trade(1, 0, "buy", 9, 90))
    key = evening.to_merchant(200, 4) if side == "vendor_sell" else evening.sale(200, 4, 8_000)
    evening.book()
    evening.delete(evening.only(side).trade_id)
    evening.upload()
    opened = evening.review()
    assert opened.found.proposals == []
    assert [(c.proposal.key, c.state) for c in opened.found.closed] == [(key, "deleted")]
    evening.purchase(100, 3, 30)
    evening.book()
    assert evening.world.rows(side) == []
    evening.put_back(key)
    evening.book()
    assert evening.only(side).qty == 4


def test_a_sale_that_the_user_turned_into_used_by_me_was_not_deleted() -> None:
    """Offered under "Put back", its units would go a second time."""
    evening = Evening(trade(1, 0, "buy", 9, 90))
    evening.sale(200, 4, 8_000)
    evening.book()
    evening.edit(evening.only("sell").trade_id, side="adjust", qty=-4, total=0)
    evening.upload()
    opened = evening.review()
    assert (opened.found.proposals, opened.found.closed) == ([], [])


def test_the_units_that_were_missing_go_with_the_trade_that_the_user_deletes() -> None:
    evening = Evening()
    evening.from_merchant(0, 5, 50, sku=CLOTH)
    evening.sale(200, 8, 800)
    evening.book()
    assert [t.side for t in evening.world.trades.values()] == ["buy", "adjust", "sell"]
    evening.delete(evening.only("sell").trade_id)
    evening.book()
    assert evening.ledger() == []


def test_what_the_user_edits_stays() -> None:
    evening = Evening()
    evening.purchase(100, 10, 9_590)
    evening.book()
    evening.edit(1, total=9_000)
    evening.upload()
    assert evening.offered() == []
    evening.sale(200, 4, 8_000)
    evening.book()
    assert evening.ledger()[0] == (100, "buy", 111, 10, 9_000)


def test_the_user_deletes_the_data_and_uploads_it_again() -> None:
    evening = Evening(trade(1, 0, "buy", 9, 90))
    booked, left = evening.sale(200, 12, 8_000, 400), evening.purchase(300, 5, 500)
    sold = evening.to_merchant(150, 2)
    evening.book({booked: BOOK, sold: BOOK, left: LEAVE})
    before = evening.picture()
    evening.world.delete_data()
    evening.upload()
    assert evening.offered() == [left]
    evening.book({left: LEAVE})
    assert evening.picture() == before


# --- undo (4) ------------------------------------------------------------------------------


def one_booked(evening: Evening) -> Mapping[str, Answer]:
    evening.from_merchant(500, 4, 40, sku=CLOTH)
    return {evening.sale(1_000, 40, 4_000, 200): BOOK}


def two_left(evening: Evening) -> Mapping[str, Answer]:
    return {evening.purchase(500, 5, 500): LEAVE, evening.to_merchant(600, 5): LEAVE}


def one_taken(evening: Evening) -> Mapping[str, Answer]:
    evening.log(
        trade(3, 700, "buy", 12, 1_200, house=117, note="mine", opp_id=7),
        trade(4, 700, "move", 12, 0, house=117, to_house=111),
    )
    key = evening.purchase(600, 10, 900, house=117, hand=Hand((3,), None))
    return {key: Answer("book", hand="take")}


def one_kept(evening: Evening) -> Mapping[str, Answer]:
    evening.log(trade(3, 700, "buy", 12, 1_200))
    return {evening.purchase(600, 10, 900, hand=Hand((3,), None)): Answer("book", hand="mine")}


def one_beside(evening: Evening) -> Mapping[str, Answer]:
    evening.log(trade(3, 700, "buy", 12, 1_200))
    return {evening.purchase(600, 10, 900, hand=Hand((3,), None)): Answer("book", hand="both")}


def two_corrected(evening: Evening) -> Mapping[str, Answer]:
    evening.purchase(500, 10, 900)
    evening.purchase(510, 10, 900)
    evening.book()
    trades = [i for i, t in evening.world.trades.items() if t.source == "addon"]
    changes = [(trades[0], 2, 30), (trades[1], -3, -300)]
    return {evening.corrects(change): BOOK for change in changes}


def two_lost(evening: Evening) -> Mapping[str, Answer]:
    return {evening.lost(t, 5, 500): BOOK for t in (500, 600)}


def one_sold_to_a_merchant(evening: Evening) -> Mapping[str, Answer]:
    return {evening.to_merchant(500, 20): BOOK}


def one_bought_back(evening: Evening) -> Mapping[str, Answer]:
    key = evening.to_merchant(500, 20)
    evening.book({key: BOOK})
    return {f"correction:{evening.bought_back(600, key, 3)}": BOOK}


def one_craft(evening: Evening) -> Mapping[str, Answer]:
    evening.from_merchant(400, 9, 90)
    return {evening.craft(500, {CLOTH: 20, THREAD: 3}, BAG, 2): BOOK}


@pytest.mark.parametrize(
    "answered",
    [
        one_booked,
        two_left,
        one_taken,
        one_kept,
        one_beside,
        two_corrected,
        two_lost,
        one_sold_to_a_merchant,
        one_bought_back,
        one_craft,
    ],
)
def test_an_undo_gives_back_what_was_there(
    answered: Callable[[Evening], Mapping[str, Answer]],
) -> None:
    evening = Evening(trade(1, 0, "buy", 5, 500), trade(2, 0, "buy", 9, 90, house=117))
    evening.world.next_id = 100
    answers = answered(evening)
    before = evening.picture()
    offered = evening.offered()
    number = evening.book(answers)
    assert evening.picture() != before
    evening.undo(number)
    if answered is two_left:  # nothing was written that could be taken back
        assert set(evening.world.decisions.values()) == {"left"}
    else:
        assert evening.picture() == before
        assert evening.offered() == offered
        evening.book(answers)
        evening.undo(number)
        assert evening.picture() == before


@pytest.mark.parametrize(("how", "t"), [("take", 102), ("mine", 160)])
def test_the_undo_of_the_first_booking_takes_the_correction_with_it(
    how: HandAnswer, t: int
) -> None:
    evening = Evening(trade(1, 160, "buy", 10, 9_590, note="mine"))
    key = evening.purchase(102, 10, 9_590, hand=Hand((1,), how))
    evening.book()
    evening.corrects((1, 0, 10))
    evening.book()
    assert evening.ledger() == [(t, "buy", 111, 10, 9_600)]
    evening.undo(1)
    assert evening.world.trades == {1: trade(1, 160, "buy", 10, 9_590, note="mine")}
    assert (evening.world.links, evening.world.decisions) == ([], {})
    assert key in evening.offered()


def test_the_undo_of_the_second_booking_leaves_the_first() -> None:
    evening = Evening()
    key = evening.purchase(100, 10, 9_590)
    evening.book()
    first = evening.picture()
    correction = evening.corrects((1, 0, 10))
    evening.book()
    evening.undo(2)
    assert evening.picture() == first
    assert evening.world.decisions == {record_of(key): "booked"}
    assert evening.offered() == [correction]


def test_an_undo_takes_what_the_user_edited_with_it() -> None:
    evening = Evening(trade(1, 160, "buy", 10, 10_000, note="mine"))
    evening.purchase(102, 10, 9_590, hand=Hand((1,), "take"))
    evening.book()
    evening.edit(1, qty=12, total=11_400)
    evening.undo(1)
    assert evening.ledger() == [(160, "buy", 111, 10, 10_000)]
    evening = Evening()
    evening.purchase(100, 10, 9_590)
    evening.book()
    evening.corrects((1, 0, 10))
    evening.book()
    evening.edit(1, qty=8, total=7_000)
    evening.undo(2)
    t = evening.world.trades[1]
    assert (t.qty, t.total, t.unit_price) == (10, 9_590, 959)


def test_an_undo_leaves_what_an_earlier_booking_wrote_and_the_user_edited() -> None:
    evening = Evening(trade(1, 0, "buy", 5, 500))
    key = evening.to_merchant(100, 5)
    evening.book()
    back = evening.bought_back(200, key, 2)
    evening.book()
    evening.edit(evening.only("vendor_sell").trade_id, total=80)
    evening.undo(2)
    assert evening.records(evening.only("vendor_sell", qty=3, total=80)) == [record_of(key)]
    assert evening.offered() == [f"correction:{back}"]


@pytest.mark.parametrize(
    ("side", "made", "back"),
    [
        ("vendor_sell", {"side": "adjust", "qty": -5}, ("adjust", -4, 90, 0)),
        ("sell", {"side": "adjust", "qty": -5, "cut": 0}, ("adjust", -4, 90, 0)),
        ("sell", {"side": "vendor_sell", "cut": 0}, ("vendor_sell", 4, 90, 0)),
        ("sell", {"note": "to a friend"}, ("sell", 4, 90, 5)),
    ],
)
def test_an_undo_leaves_what_the_user_has_made_of_his_trade(
    side: Any, made: dict[str, Any], back: tuple[str, int, int, int]
) -> None:
    """He sold 4 and the addon says 5. Later he says that he used them himself, or that a merchant
    got them. The undo gives back units and money, and neither makes goods out of nothing nor
    stumbles over a cut that only a sale has."""
    cut = 5 if side == "sell" else 0
    logged = trade(1, 0, "buy", 9, 90), trade(2, 130, side, 4, 90, cut=cut)
    evening = Evening(*logged)
    hand = Hand((2,), "take")
    if side == "sell":
        evening.sale(100, 5, 200, 10, hand=hand)
    else:
        evening.to_merchant(100, 5, hand=hand)
    number = evening.book()
    evening.edit(2, **made)
    evening.undo(number)
    t = evening.world.trades[2]
    assert (t.side, t.qty, t.total, t.cut) == back
    assert (t.ts, t.unit_price) == (logged[1].ts, logged[1].unit_price)


def test_what_a_later_booking_wrote_beside_it_stays() -> None:
    evening = Evening()
    evening.purchase(100, 10, 9_590)
    evening.book()
    evening.sale(200, 4, 8_000, 400)
    evening.book()
    evening.undo(1)
    assert evening.ledger() == [(199, "adjust", 111, 4, 0), (200, "sell", 111, 4, 8_000)]
    assert evening.offered() == [evening.entries[0].key]


def test_an_undo_that_a_trade_logged_by_hand_needs_is_refused() -> None:
    evening = Evening()
    evening.purchase(100, 10, 9_590)
    evening.book()
    evening.log(trade(2, 200, "sell", 7, 900))
    source = evening.world.source()
    with pytest.raises(LedgerError, match="a trade logged by hand would lack 7 units") as error:
        booking.undo(source, evening.found(source), 1)
    assert error.value.trade_id == 2


def test_a_trade_logged_by_hand_gets_the_goods_of_its_own_faction() -> None:
    """Also when the user plays for the other one."""
    evening = Evening(
        trade(1, 0, "buy", 5, 500, house=114), trade(2, 200, "sell", 5, 900, house=114)
    )
    evening.from_merchant(50, 5, 40, sku=CLOTH, guid=ORK)
    evening.sale(100, 5, 450, house=114, guid=ORK)
    evening.book()
    assert evening.ledger()[1:3] == [(50, "buy", 114, 5, 40), (100, "sell", 114, 5, 450)]


def test_after_an_undo_a_trade_on_blackwater_is_the_users_again() -> None:
    """What he had bought for it he has deleted, because a booked purchase had come in between."""
    held = [trade(i, 0, "buy", 5, 50, house=house) for i, house in enumerate((111, 114, 117), 1)]
    evening = Evening(*held, trade(4, 200, "sell", 5, 900, house=117))
    sale = evening.sale(200, 5, 900, house=117, guid=ORK, hand=Hand((4,), None))
    evening.book({sale: Answer("book", hand="mine"), evening.purchase(20, 5, 60, house=117): BOOK})
    evening.delete(3)
    evening.undo(1)
    assert evening.ledger()[2:] == [(199, "move", 111, 5, 0), (200, "sell", 117, 5, 900)]


def test_an_undo_does_not_bring_back_a_sale_to_a_merchant_that_was_deleted() -> None:
    evening = Evening(trade(1, 0, "buy", 5, 500))
    key = evening.to_merchant(100, 5)
    evening.book()
    evening.bought_back(200, key, 5)
    second = evening.purchase(300, 1, 50, sku=LEATHER)
    assert evening.book() == 2
    assert evening.world.rows() == [
        ("buy", 111, CLOTH, 5, 500, 0),
        ("buy", 111, LEATHER, 1, 50, 0),
    ]
    evening.undo(2)
    assert evening.world.rows() == [("buy", 111, CLOTH, 5, 500, 0)]
    assert evening.offered() == [second]


@pytest.mark.parametrize("merchant", [True, False])
def test_an_undo_opens_a_correction_that_was_left_out(merchant: bool) -> None:
    evening = Evening(trade(9, 0, "buy", 5, 500))
    key = evening.to_merchant(100, 5) if merchant else evening.purchase(100, 10, 9_590)
    evening.book()
    if merchant:
        correction = f"correction:{evening.bought_back(200, key, 2)}"
    else:
        correction = evening.corrects((10, 0, 10))
    evening.book({correction: LEAVE})
    assert evening.world.decisions[record_of(correction)] == "left"
    other = evening.purchase(300, 1, 50, sku=LEATHER)
    evening.book()
    evening.undo(2)
    assert evening.world.decisions[record_of(correction)] == "left"
    evening.undo(1)
    assert evening.world.decisions == {}
    assert key in evening.offered()
    assert other in evening.offered()


def test_a_correction_that_was_left_out_stays_so_while_it_has_another_trade() -> None:
    evening = Evening()
    for t in (100, 200):
        evening.purchase(t, 10, 900)
        evening.book()
    correction = evening.corrects((1, 0, 5), (2, 0, 5))
    evening.book({correction: LEAVE})
    evening.undo(2)
    assert evening.world.decisions[record_of(correction)] == "left"


@pytest.mark.parametrize("logged", [True, False])
def test_an_undo_takes_guesses_with_it_whose_records_are_gone(logged: bool) -> None:
    mine = [trade(1, 0, "buy", 4, 40), trade(2, 300, "sell", 4, 400)] if logged else []
    evening = Evening(*mine)
    key = evening.sale(200, 6, 600, hand=Hand((2,), None) if logged else None)
    evening.book({key: Answer("book", hand="take" if logged else None)})
    assert evening.only("adjust").qty == (2 if logged else 6)
    evening.world.delete_data()
    evening.undo(1)
    assert list(evening.world.trades.values()) == mine


# --- put back (4) --------------------------------------------------------------------------


def test_what_was_left_or_deleted_can_be_put_back() -> None:
    evening = Evening()
    left, deleted = evening.purchase(100, 10, 9_590), evening.purchase(200, 5, 4_700)
    booked = evening.purchase(300, 1, 100)
    evening.book({left: LEAVE, deleted: BOOK, booked: BOOK})
    evening.delete(1)
    source = evening.world.source()
    for key in (booked, "purchase:x"):
        with pytest.raises(AnswerError, match="no such entry") as error:
            booking.put_back(evening.found(source), [left, key])
        assert error.value.key == key
    evening.put_back(left)
    assert evening.offered() == [left]
    evening.put_back(deleted)
    assert evening.offered() == [left, deleted]
    assert evening.world.decisions == {record_of(booked): "booked"}


# --- stock and gold (5) --------------------------------------------------------------------


def counted(evening: Evening, t: int, guid: str = ALDA, **goods: Any) -> Evening:
    """The character is looked at while it leaves the auction house."""
    evening.plays[guid].close(t)
    evening.plays[guid].look(t, **goods)
    evening.upload()
    return evening


@pytest.mark.parametrize(
    ("answer", "total", "profit", "note"),
    [(StockAnswer("used"), 130, 0, "used by me"), (StockAnswer("lost"), 0, -130, "lost")],
)
def test_13_too_many_in_the_ledger(answer: StockAnswer, total: int, profit: int, note: str) -> None:
    """30 at 10 each on Alliance and 10 on Blackwater; the game shows 27."""
    evening = Evening(trade(1, 0, "buy", 30, 300), trade(2, 5, "buy", 10, 500, house=117))
    counted(evening, 900, bags=[(CLOTH, 12)], bank=[(CLOTH, 5)], mail=[(CLOTH, 10)])
    evening.book(stock={CLOTH: answer})
    assert evening.ledger()[2:] == [(900, "adjust", 111, -13, total)]
    assert evening.world.profits() == [profit]
    assert (evening.only("adjust").source, evening.only("adjust").note) == ("form", note)
    assert (evening.world.links, evening.world.decisions) == ([], {})
    (line,) = evening.review().stock
    assert (line.ledger, line.game) == (27, 27)


@pytest.mark.parametrize(
    ("home_house", "houses"),
    [(111, [111, 117, 114]), (114, [114, 117, 111]), (117, [117, 111, 114])],
)
def test_the_home_house_of_the_user_gives_first(home_house: int, houses: list[int]) -> None:
    trades = [trade(i, 0, "buy", 2, 2 * h, house=h) for i, h in enumerate((111, 114, 117), 1)]
    evening = counted(Evening(*trades, home_house=home_house), 900, bags=[(CLOTH, 1)])
    evening.book(stock={CLOTH: StockAnswer("used")})
    assert [row[2:] for row in evening.ledger()[3:]] == [
        (houses[0], -2, 2 * houses[0]),
        (houses[1], -2, 2 * houses[1]),
        (houses[2], -1, houses[2]),
    ]


def test_goods_that_the_ledger_does_not_know_are_added_at_the_cost_the_user_types() -> None:
    evening = counted(Evening(trade(1, 0, "buy", 2, 20)), 900, bags=[(CLOTH, 5), (LEATHER, 3)])
    evening.book(stock={CLOTH: StockAnswer("add", 12), LEATHER: StockAnswer("add")})
    added = [t for t in evening.world.trades.values() if t.side == "adjust"]
    assert [(t.sku_id, t.house_id, t.qty, t.total, t.source, t.note) for t in added] == [
        (CLOTH, 111, 3, 36, "form", "stock count"),
        (LEATHER, 111, 3, 0, "form", "stock count"),
    ]


def test_one_unit_is_a_difference_too() -> None:
    evening = counted(Evening(trade(1, 0, "buy", 5, 50)), 900, bags=[(CLOTH, 4), (LEATHER, 1)])
    evening.book(stock={CLOTH: StockAnswer("lost"), LEATHER: StockAnswer("add", 7)})
    assert evening.world.held() == {(111, CLOTH): (4, 40), (111, LEATHER): (1, 7)}


def test_goods_are_added_on_the_house_of_the_character_who_holds_most_of_them() -> None:
    evening = counted(Evening(), 900, bags=[(CLOTH, 2)])
    counted(evening, 950, ORK, bags=[(CLOTH, 3)])
    evening.book(stock={CLOTH: StockAnswer("add", 12)})
    assert evening.ledger() == [(950, "adjust", 114, 5, 60)]


def test_a_stock_answer_gets_the_time_of_the_last_trade_when_that_is_later() -> None:
    late, other = trade(1, 1_000, "buy", 5, 50), trade(2, 1_050, "buy", 1, 90, sku=LEATHER)
    evening = Evening(replace(late, ts=late.ts.replace(microsecond=5)), other)
    counted(evening, 900, bags=[(CLOTH, 3)])
    evening.book(stock={CLOTH: StockAnswer("used")})
    assert (1_001, "adjust", 111, -2, 20) in evening.ledger()
    evening = Evening(trade(1, 0, "buy", 5, 50), trade(2, 1_100, "sell", 2, 90))
    counted(evening, 900, bags=[(CLOTH, 5)])
    evening.book(stock={CLOTH: StockAnswer("add", 1)})
    assert evening.ledger()[-1] == (1_100, "adjust", 111, 2, 2)


def test_the_difference_is_counted_again_when_it_is_booked() -> None:
    """A guess goes with the booking, and with it the units that seemed to be too many."""
    evening = Evening()
    evening.from_merchant(100, 10, 100, sku=CLOTH)
    evening.sale(200, 4, 400)
    evening.book()
    assert evening.world.held() == {(111, CLOTH): (6, 60)}
    evening.log(trade(90, 150, "buy", 4, 80))  # the user remembers a purchase
    counted(evening, 900, bags=[(LEATHER, 1)])
    assert evening.review().stock[0].ledger == 10
    evening.book(stock={CLOTH: StockAnswer("used")})
    assert (evening.world.held(), evening.world.rows("adjust")) == ({}, [])


@pytest.mark.parametrize(
    ("sku", "do"),
    [
        (CLOTH, "add"),
        (LEATHER, "used"),
        (LEATHER, "lost"),
        (SCALE, "used"),
        (BAG, "lost"),
        (7, "add"),
    ],
)
def test_a_stock_answer_that_does_not_fit(sku: int, do: Any) -> None:
    """Too many cloth, too few leather, as many scales, an open bag, and nothing known of 7."""
    trades = [trade(1, 0, "buy", 5, 50), trade(2, 0, "buy", 5, 50, sku=SCALE)]
    evening = Evening(*trades, trade(3, 0, "buy", 5, 50, sku=BAG))
    evening.purchase(100, 1, 90, sku=BAG)
    counted(evening, 900, bags=[(CLOTH, 3), (LEATHER, 1), (SCALE, 5)])
    with pytest.raises(AnswerError) as error:
        evening.book({}, stock={sku: StockAnswer(do)})
    assert error.value.key == str(sku)
    assert str(error.value) == "the ledger and the game agree on this item"


def test_the_gold_is_entered_with_the_time_of_the_reading() -> None:
    evening = Evening()
    for look, fits in ((None, False), (900, True), (900, False), (901, True)):
        if look:
            counted(evening, look, gold=120 * GOLD + look)
        had = evening.world.wallet
        evening.book()
        assert evening.world.wallet == had  # nobody asked for it
        if fits:
            evening.book(wallet=True)
            assert evening.world.wallet == (120 * GOLD + (look or 0), T0 + (look or 0))
        else:
            with pytest.raises(AnswerError, match="there is no gold to enter") as error:
                evening.book(wallet=True)
            assert error.value.key == ""


def test_stock_answers_and_gold_survive_an_undo() -> None:
    evening = counted(Evening(), 900, gold=GOLD, bags=[(LEATHER, 3)])
    evening.purchase(100, 1, 90)
    evening.book(stock={LEATHER: StockAnswer("add", 5)}, wallet=True)
    evening.undo(1)
    assert evening.ledger() == [(900, "adjust", 111, 3, 15)]
    assert evening.world.wallet == (GOLD, T0 + 900)


# --- what no column can hold ----------------------------------------------------------------


def too_much() -> AbstractContextManager[object]:
    why = "an entry has more units or more gold than the ledger can hold"
    return pytest.raises(LedgerError, match=why)


@pytest.mark.parametrize("over", [0, 1])
@pytest.mark.parametrize(
    ("what", "most"), [("craft", INT), ("add", INT), ("lost", INT), ("used", BIGINT)]
)
def test_a_row_that_the_ledger_cannot_hold(what: Any, most: int, over: int) -> None:
    """Each number of a file is checked, but not their sum. The dry run has to say it too."""
    n, evening, stock = most + over, Evening(), {CLOTH: StockAnswer(what, 1)}
    if what == "craft":
        evening.craft(100, {CLOTH: 1}, BAG, n)
        stock = {}
    elif what == "add":
        places = [(CLOTH, 10_000_000)] * 214
        counted(evening, 900, bags=[*places, (CLOTH, n - 2_140_000_000)])
    else:
        units, total = (n, 0) if what == "lost" else (5, n)
        evening = counted(Evening(trade(1, 0, "buy", units, total)), 900, bags=[(LEATHER, 1)])
    with too_much() if over else nullcontext():
        evening.book(stock=stock)


@pytest.mark.parametrize("over", [0, 1])
def test_a_trade_that_grows_beyond_what_the_ledger_can_hold(over: int) -> None:
    """The letter says that a purchase was dearer, and the user had raised it already."""
    evening = Evening()
    evening.purchase(100, 5, 450)
    evening.book()
    evening.edit(1, total=BIGINT - 100)
    evening.corrects((1, 0, 100 + over))
    with too_much() if over else nullcontext():
        evening.book()


# --- entries that the readers make of the records --------------------------------------------


def read(world: World) -> Opened:
    source = world.source()
    return booking.review(source, interpret(source))


def booked_by_the_readers(world: World) -> LedgerChange:
    """What the page has ticked."""
    opened = read(world)
    change = booking.book(opened, booking.defaults(opened.found))
    world.apply(change)
    return change


def test_each_of_several_that_add_up_to_another_trade_is_booked_for_itself() -> None:
    """The user says that the 30 pieces he has logged are none of these."""
    play = Play()
    play.open(0)
    records = play.buy(10, 10, 1_000), play.buy(60, 20, 4_000)
    world = World(play, trades=[trade(9, 120, "buy", 30, 5_000)])
    opened = read(world)
    (p,) = opened.found.proposals
    answers = {p.key: Answer("book", hand="both")}
    world.apply(booking.book(opened, Request(answers, {}, {}, False)))
    assert [(k.record_id, world.trades[k.trade_id].qty) for k in world.links] == [
        (records[0], 10),
        (records[1], 20),
    ]
    play.won(500, 62, 20, 3_900)  # only this one was cheaper than the game had said
    world.add(play)
    booked_by_the_readers(world)
    assert sorted((t.qty, t.total) for t in world.trades.values()) == [
        (10, 1_000),
        (20, 3_900),
        (30, 5_000),
    ]
    (cheap,) = (i for i, t in world.trades.items() if t.qty == 10)
    world.apply(LedgerChange(delete={cheap}))
    assert [(c.proposal.records, c.state) for c in read(world).found.closed] == [
        ([records[0]], "deleted")
    ]


# --- files made by hand --------------------------------------------------------------------


def test_a_correction_of_many_sales_by_many_lines_does_not_fill_the_memory() -> None:
    """1,000 sales of one unit and one of 1,000, all bought back in 1,000 lines, of which the last
    one takes the single units: one correction with 1,001 trades and 1,000 records."""
    n = 1_000
    play = Play()
    for i in range(n):
        play.shop(100 + i, (CLOTH, -1, 25, 0, 0))
    play.shop(100 + n, (CLOTH, -n, 25, 0, 0))
    world = World(play, trades=[trade(1, 0, "buy", 2 * n + 1, 2 * n + 1)])
    booked_by_the_readers(world)
    for i in range(n - 1):
        play.shop(2 * n + 100 + i, (CLOTH, 1, 25, 0, 0))
    play.shop(3 * n + 100, (CLOTH, n, 25, 0, 0))
    world.add(play)
    tracemalloc.start()
    booked_by_the_readers(world)
    _, most = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert [row[:4] for row in world.rows("vendor_sell")] == [("vendor_sell", 111, CLOTH, 1)]
    assert most < 10_000_000


def test_a_sale_of_which_thousands_of_lines_bought_something_back_takes_no_time() -> None:
    n = 40_000
    evening = Evening(trade(1, 0, "buy", 2 * n, 2 * n))
    key = evening.to_merchant(100, 2 * n)
    evening.book()
    lines = [f"AAAA0001-{T0}-{i}-1" for i in range(100, 100 + n)]
    evening.sold[record_of(key)].back += [ShopBack(line, 1, True) for line in lines]
    evening.world.decisions |= dict.fromkeys(lines, "booked")
    start = time.process_time()
    evening.book({})
    assert time.process_time() - start < 4
    assert evening.ledger()[1:] == [(100, "vendor_sell", 111, n, 25 * n)]


def test_the_undo_of_an_entry_that_was_joined_of_many_takes_no_time() -> None:
    """The user has logged one craft and says that the 300 of the addon are others. Each of their
    600 rows is linked with all 300 records."""
    n = 300
    evening = Evening(trade(1, 0, "buy", 9_000, 9_000), trade(2, 9_000, "craft_in", 1, 0, batch=1))
    evening.log(trade(3, 9_000, "craft_out", n, 0, sku=BAG, batch=1))
    records = [evening.plays[ALDA].cast(100 + i, 901) for i in range(n)]
    rows = [
        row
        for i, r in enumerate(records)
        for row in (
            Row(T0 + 100 + i, 111, CLOTH, "craft_in", 5, 0, craft=r),
            Row(T0 + 100 + i, 111, BAG, "craft_out", 1, 0, craft=r),
        )
    ]
    key = evening.offer("craft", records[0], *rows, records=records, hand=Hand((3,), "mine"))
    before = evening.picture()
    evening.book({key: Answer("book", hand="both")})
    start = time.process_time()
    evening.undo(1)
    assert time.process_time() - start < 1.5
    assert evening.picture() == before


# --- anything in any order -----------------------------------------------------------------


class Restless(Evening):
    """A user who does anything at any time, and whose records come in any order."""

    def __init__(self, seed: int) -> None:
        super().__init__()
        self.rng = random.Random(seed)
        self.logged: dict[int, Trade] = {}  # by hand, as the user wrote them
        self.gone: set[str] = set()  # records whose trades the user has deleted
        self.seen: Counter[str] = Counter()

    def found(self, source: Source) -> Interpretation:
        """With the trades logged by hand that an entry may be, as `fah.addon.hand` finds them."""
        out, used = super().found(source), set[int]()
        for p in out.proposals:
            p.hand = None
            if p.kind not in ("purchase", "sale"):
                continue
            row, trades = p.rows[0], [source.trades[i] for i in sorted(source.by_hand)]
            like = [
                t
                for t in trades
                if (t.side, t.sku_id, t.house_id) == (row.side, row.sku, row.house)
            ]
            fit = [t.trade_id for t in like if t.qty == row.qty and t.trade_id not in used]
            if fit:
                p.hand = Hand((fit[0],), "take")
                used.add(fit[0])
            elif like:
                p.hand = Hand(tuple(t.trade_id for t in like), None)
        return out

    # --- the steps ---

    def does_something(self) -> None:
        steps = [self.play] * 6 + [self.answer] * 3 + [self.logs, self.logs, self.take_back]
        steps += [self.edits, self.deletes, self.starts_again, self.counts, self.changes_his_mind]
        self.rng.choice(steps)()

    def play(self) -> None:
        """Something happens in the game, and its record comes with the next upload."""
        rng = self.rng
        t, qty, sku = rng.randrange(8 * DAY), rng.randint(1, 12), rng.choice((CLOTH, THREAD))
        guid = rng.choice((ALDA, ALDA, ORK))
        house, total = rng.choice((HOMES[guid], 117)), qty * rng.randint(1, 99)
        match rng.choice(
            ("buy", "buy", "sell", "sell", "craft", "lost", "to", "from", "back", "news")
        ):
            case "buy":
                self.purchase(t, qty, total, house=house, sku=sku, guid=guid)
            case "sell":
                self.sale(t, qty, total, total // 20, house=house, sku=sku, guid=guid)
            case "craft":
                self.craft(t, {CLOTH: qty, THREAD: 1}, BAG, 1)
            case "lost":
                self.lost(t, qty, total, house=rng.choice((111, 117)), sku=sku)
            case "to":
                self.to_merchant(t, qty, sku=sku, guid=guid)
            case "from":
                self.from_merchant(t, qty, 10 * qty, sku=sku, guid=guid)
            case "back" if self.sold:
                record = rng.choice(sorted(self.sold))
                sale = self.sold[record]
                if left := sale.net([b.record for b in sale.back]):
                    units = rng.choice((left, rng.randint(1, left)))
                    self.bought_back(8 * DAY, f"merchant:{record}", units, sure=rng.random() < 0.8)
            case "news":
                bought = {k.trade_id for k in self.world.source().links if k.kind == "buy_ok"}
                if bought:
                    old = self.world.trades[rng.choice(sorted(bought))]
                    units = rng.choice((-old.qty, rng.randint(-old.qty, 3)))
                    self.corrects((old.trade_id, units, rng.randint(-50, 50)))

    def logs(self) -> None:
        rng, i = self.rng, self.world.next_id
        side, qty = rng.choice(("buy", "buy", "sell")), rng.randint(1, 12)
        house, sku = rng.choice((111, 114, 117)), rng.choice((CLOTH, THREAD))
        t = trade(i, rng.randrange(8 * DAY), side, qty, 50 * qty, house=house, sku=sku, note="mine")
        if self.writes({**self.world.trades, i: t}):
            self.logged[i] = t
            self.world.next_id += 1

    def answer(self) -> None:
        rng, opened = self.rng, self.review()
        answers: dict[str, Answer] = {}
        taken: set[int] = set()
        for p in opened.found.proposals:
            if (dice := rng.random()) < 0.3:
                if dice < 0.1:
                    answers[p.key] = LEAVE
                continue
            free = [i for i in p.hand.trades if i not in taken] if p.hand else []
            how: Any = (
                rng.choice(("take", "mine", "both") if free else ("both",)) if p.hand else None
            )
            named = rng.choice(free) if how in ("take", "mine") else None
            taken |= {named} if named else set()
            answers[p.key] = Answer("book", hand=how, trade=named)
        costs = {(111, CLOTH): 7} if rng.random() < 0.2 else {}
        stock = {
            line.sku: StockAnswer(
                rng.choice(("used", "lost")) if line.ledger > line.game else "add"
            )
            for line in opened.stock
            if not line.open and line.ledger != line.game and rng.random() < 0.5
        }
        try:
            change = booking.book(opened, Request(answers, costs, stock, False))
        except LedgerError as error:
            assert error.trade_id in opened.source.by_hand
            self.seen["refused"] += 1
            return
        self.write(change)
        self.seen["booked"] += len(change.decisions)

    def take_back(self) -> None:
        numbers = sorted({k.booking for k in self.world.links})
        if numbers:
            source, number = self.world.source(), self.rng.choice(numbers)
            try:
                change = booking.undo(source, self.found(source), number)
            except LedgerError as error:
                assert error.trade_id in source.by_hand
                self.seen["not undone"] += 1
                return
            self.write(change, number)
            self.seen["undone"] += 1

    def changes_his_mind(self) -> None:
        """Books what is ticked and takes it back at once. All is as it was then, unless the
        booking has deleted a trade that is not made again: no undo brings it back."""
        self.write(booking.book(self.review(), NOTHING))  # this is never refused
        had, first = self.picture(), self.review().first
        if first is None or None in first.decisions.values():
            return  # refused, or nothing is left of what a record had written
        if any(self.world.trades[i].source == "form" for i in first.delete):
            return  # nor of what the user had made of it
        number = self.world.apply(first)
        assert booking.book(self.review(), NOTHING) == LedgerChange()
        source = self.world.source()
        try:
            change = booking.undo(source, self.found(source), number)
        except LedgerError as error:
            # Units of his that had no purchase have one now, and he cannot give it away again.
            assert error.trade_id in source.by_hand
            return
        self.world.apply(change, number)
        assert self.picture() == had
        self.seen["undone at once"] += 1

    def write(self, change: LedgerChange, number: int | None = None) -> None:
        for i in change.delete & self.logged.keys():
            assert self.world.source().links_of[i]  # booked, and a correction left nothing of it
            del self.logged[i]
        self.world.apply(change, number)
        self.gone -= change.decisions.keys()
        source = self.world.source()
        for record, sale in self.sold.items():
            rows = [source.trades[k.trade_id] for k in source.links if k.record_id == record]
            back = [b.record for b in sale.back if source.decisions.get(b.record) == "booked"]
            his = [t for t in rows if t.source == "form" and (t.side == "vendor_sell" or t.qty < 0)]
            made = sum(t.qty for t in rows if t.source == "addon")
            assert made <= max(0, sale.net(back) - sum(abs(t.qty) for t in his))

    def edits(self) -> None:
        trades = [t for t in self.world.trades.values() if t.side not in ("craft_in", "craft_out")]
        if trades:
            old = self.rng.choice(trades)
            qty = self.rng.randint(1, 12)
            new = replace(old, qty=qty, total=qty * old.unit_price, source="form")
            if old.side == "vendor_sell" and self.rng.random() < 0.3:
                new = replace(new, side="adjust", qty=-qty)  # "used by me"
            if self.writes({**self.world.trades, old.trade_id: new}) and not self.taken(old):
                self.logged |= {old.trade_id: new} if old.trade_id in self.logged else {}

    def deletes(self) -> None:
        """A craft and a sale to a merchant go with all their rows."""
        if self.world.trades:
            t = self.rng.choice(list(self.world.trades.values()))
            links, out = self.world.source().links_of, {t.trade_id}
            mine = {k.record_id for k in links.get(t.trade_id, ())}
            for i, other in self.world.trades.items():
                sale = t.side == other.side == "vendor_sell"
                if (t.batch is not None and other.batch == t.batch) or (
                    sale and mine & {k.record_id for k in links.get(i, ())}
                ):
                    out.add(i)
            if self.writes({i: t for i, t in self.world.trades.items() if i not in out}):
                self.gone |= {k.record_id for i in out for k in links.get(i, ())}
                self.world.links = [k for k in self.world.links if k.trade_id not in out]
                self.logged = {i: t for i, t in self.logged.items() if i not in out}

    def starts_again(self) -> None:
        """The user deletes the addon's data, and the next upload brings all of it."""
        self.world.delete_data()
        self.upload()

    def counts(self) -> None:
        goods = [(sku, self.rng.randrange(20)) for sku in (CLOTH, THREAD, BAG)]
        counted(self, 9 * DAY, bags=goods)

    def writes(self, trades: dict[int, Trade]) -> bool:
        """What the trade log does: nothing that the ledger refuses."""
        try:
            core.validate(trades.values())
        except LedgerError:
            return False
        self.world.trades = trades
        return True

    def taken(self, t: Trade) -> bool:
        """Whether an answer has changed this trade. An undo gives back what was there then."""
        return any(k.before for k in self.world.links if k.trade_id == t.trade_id)

    # --- what holds after each of them ---

    def check(self) -> None:
        source, trades = self.world.source(), self.world.trades
        core.validate(trades.values())
        assert all(core.money_agrees(t.qty, t.unit_price, t.total) for t in trades.values())
        booked = {r for r, decision in source.decisions.items() if decision == "booked"}
        assert booked - {k.record_id for k in source.links} <= self.gone
        assert source.trades_of.keys() <= booked
        for i, t in self.logged.items():
            assert self.taken(t) or trades[i] == t


@pytest.mark.parametrize("seed", range(40))
def test_whatever_the_user_does_the_ledger_and_its_links_hold(seed: int) -> None:
    user = Restless(seed)
    for _ in range(60):
        user.does_something()
        user.check()
    assert user.seen["booked"]
    assert user.seen["undone"] + user.seen["undone at once"]
