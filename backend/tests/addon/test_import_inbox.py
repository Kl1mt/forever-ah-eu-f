"""The JSON of the import page: the list, the preview and the answers (spec 13 sections 3 to 6).

What the readers and the booking would find is built by hand here. Every answer is checked against
the types in `frontend/src/lib/api.ts`, so the server and the page cannot part unnoticed.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any, get_args

import pytest

from fah.addon import inbox
from fah.addon.model import (
    DAY,
    GUESS,
    Answer,
    AnswerError,
    Closed,
    Correction,
    Hand,
    Interpretation,
    LedgerChange,
    NewRow,
    Note,
    Opened,
    Plan,
    Proposal,
    Purse,
    PurseLine,
    Question,
    Reason,
    Request,
    Row,
    StockAnswer,
    StockLine,
)
from fah.addon.store import Booking, Gap
from fah.api.common import to_json
from fah.ledger.core import LedgerError
from tests.addon import example
from tests.addon.example import BOOKED, BOOKING, BY_HAND, HELD, at, first_evening, second_evening
from tests.addon.records import (
    ALDA,
    BAG,
    BERT,
    BOLT,
    CLOTH,
    HOUR,
    ITEMS,
    LEATHER,
    NOW,
    ORK,
    POTION,
    SCALE,
    STEW,
    SUFFIXES,
    SWORD,
    T0,
    THREAD,
    TUNIC,
    Play,
    World,
    entry,
    trade,
)

LIB = Path(__file__).parents[3] / "frontend/src/lib"
API = (LIB / "api.ts").read_text()
EXAMPLE = json.loads((LIB / "addon-import.example.json").read_text())

# --- the types of the page ---------------------------------------------------------------

TOKEN = re.compile(r"(?:\s|/\*.*?\*/|//[^\n]*)*('[^']*'|\w+|\[\]|[{}<>|:;,?=]|$)", re.S)
PLAIN = {"string": str, "number": int, "boolean": bool, "null": type(None)}


@cache
def declared(name: str) -> list[Any]:
    """What a value of a type of `api.ts` may be: words, {field: (may be missing, type)},
    ("list", type) or ("record", type)."""
    found = re.search(rf"export (?:interface|type) {name}\b ?=?", API)
    assert found, name
    return Reader(found.end()).type()


class Reader:
    """Reads types as far as those of the import are written."""

    def __init__(self, start: int) -> None:
        self.tokens = (found[1] for found in TOKEN.finditer(API, start))
        self.token = next(self.tokens)

    def take(self, wanted: str | None = None) -> str:
        """The token at hand, but "" when another one is wanted."""
        if wanted not in (None, self.token):
            return ""
        token, self.token = self.token, next(self.tokens, "")
        return token

    def type(self) -> list[Any]:
        self.take("|")
        options = self.one()
        while self.take("|"):
            options = options + self.one()
        return options

    def one(self) -> list[Any]:
        if self.take("{"):
            fields = {}
            while not self.take("}"):
                name, optional = self.take(), bool(self.take("?"))
                self.take(":")
                fields[name] = optional, self.type()
                self.take(";")
            options: list[Any] = [fields]
        elif self.take("Record"):
            for word in ("<", "string", ","):
                self.take(word)
            options = [("record", self.type())]
            self.take(">")
        else:
            word = self.take()
            options = declared(word) if word[0].isupper() else [word]
        while self.take("[]"):
            options = [("list", options)]
        return options


def check(value: Any, options: list[Any], where: str) -> None:
    """Fails at the first place where `value` is not what its type says: an optional field is
    missing, never null, and there is no field that the type does not have."""
    for kind in options:
        if isinstance(kind, dict) and isinstance(value, dict):
            needed = {name for name, (optional, _) in kind.items() if not optional}
            if needed <= value.keys() <= kind.keys():
                for name, inner in value.items():
                    check(inner, kind[name][1], f"{where}.{name}")
                return
        if isinstance(kind, tuple) and isinstance(value, {"list": list, "record": dict}[kind[0]]):
            inside = value.items() if isinstance(value, dict) else enumerate(value)
            for name, inner in inside:
                check(inner, kind[1], f"{where}.{name}")
            return
        if isinstance(kind, str) and (
            type(value) is PLAIN.get(kind) or (value is True and kind == "true")
        ):
            return
        if isinstance(kind, str) and isinstance(value, str) and kind == f"'{value}'":
            return
    raise AssertionError(f"{where}: {value!r} is not what api.ts says")


# --- what goes in ------------------------------------------------------------------------


def row(
    t: int,
    side: str,
    qty: int,
    total: int,
    sku: int | None = CLOTH,
    house: int | None = 111,
    **fields: Any,
) -> Row:
    return Row(T0 + t, house, sku, side, qty, total, **fields)


# What `ledger.store.item_fields` gives, for every item of the helper.
FIELDS: dict[int, dict[str, Any]] = {
    sku: {
        "sku_id": sku,
        "item_id": item,
        "name": name,
        "suffix_name": suffix,
        "bonus_key": bonus,
        "quality": 1,
        "icon": "inv_misc_bag_10_blue",
        "icon_status": "ok",
        "class_id": 7,
        "class_name": "Tradeskill",
        "vendor_sell": 25,
    }
    for sku, item, name, suffix, bonus in [
        *((i, i, name, None, "") for i, name in ITEMS.items()),
        *((sku, TUNIC, "Tunic", n[len("Tunic ") :], b) for b, (sku, n) in SUFFIXES.items()),
    ]
}


def opened(
    *proposals: Proposal,
    world: World | None = None,
    now: int = NOW,
    since: int | None = None,
    first: tuple[NewRow, ...] = (),
    refused: LedgerError | None = None,
    hidden: tuple[str, ...] = (),
    stock: tuple[StockLine, ...] = (),
    purse: Purse | None = None,
    notes: list[Note] | None = None,
    closed: list[Closed] | None = None,
) -> Opened:
    return Opened(
        source=(world or World()).source(now=now, since=since),
        found=Interpretation(list(proposals), notes or [], closed or []),
        first=None if refused else LedgerChange(rows=list(first)),
        refused=refused,
        hidden=hidden,
        stock=stock,
        purse=purse,
        rev="0123456789abcdef",
    )


def listed(o: Opened, **more: Any) -> dict[str, Any]:
    """The list as the browser gets it."""
    given = {"plans": {}, "gaps": [], "bookings": [], "newest": None, "offered": None} | more
    answer = json.loads(to_json(inbox.page(o, items=FIELDS, **given)))
    check(answer, declared("AddonInbox"), "inbox")
    assert {int(sku) for sku in answer["items"]} == inbox.skus(o)
    return dict(answer)


def previewed(world: World, change: LedgerChange | LedgerError) -> dict[str, Any]:
    o = opened(world=world)
    answer = json.loads(to_json(inbox.preview(o, change, FIELDS)))
    check(answer, declared("AddonPreview"), "preview")
    assert {int(sku) for sku in answer["items"]} == inbox.skus(o, change)
    return dict(answer)


def one(p: Proposal, **more: Any) -> dict[str, Any]:
    """The entry that the list makes of a proposal."""
    (found,) = listed(opened(p, **more))["entries"]
    return dict(found)


def when(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, UTC)


def iso(ts: int) -> str:
    return when(ts).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- the two evenings behind the example -------------------------------------------------

FIRST_BUY = T0 - DAY + at(20, 10, 2)  # booked on the first evening as trade 298
KEYS = [e["key"] for e in EXAMPLE["inbox"]["entries"]]
FIXED, BOLTS, SCALES, CLOTHS, BAGS, SOLD_SCALES, POTIONS, LEATHERS, BLADE, OWL = KEYS


def the_evening() -> Opened:
    """What the second evening's records say, written down by hand."""
    first, tunic = first_evening()
    booked = trade(298, FIRST_BUY - T0, "buy", 10, 9_590)
    world = World(first, second_evening(first), trades=[*HELD, booked, *BY_HAND])
    letter, late, looked = at(19, 10, 30), at(19, 20, 11), T0 + at(21, 14, 2)
    owl = "Tunic of the Owl"
    house = Question(f"house:{ALDA}:sword", "house", (111, 117), ALDA, T0 + letter, "Sword")
    item = Question(f"sku:{owl.lower()}:101,102", "sku", (101, 102), ALDA, T0 + late, owl)
    craft = row(at(18, 30), "craft_in", 18, 0), row(at(18, 30), "craft_out", 3, 0, BAG)
    scales = row(at(18, 41, 7), "vendor_sell", 10, 250, SCALE, None)
    potions = row(at(18, 52, 30), "vendor_sell", 3, 90, POTION, None)
    bolts = row(at(18, 0, 12), "buy", 10, 9_590, BOLT)
    leather = row(at(19, 2, 40), "sell", 12, 2_400, LEATHER, cut=120)
    left = entry("purchase", 3, row(-DAY + at(18, 22, 41), "buy", 1, 45_000, 101))
    lines = [
        *((CLOTH, 20, 11, True), (BAG, 0, 8, True), (SCALE, 6, 0, True), (BOLT, 0, 10, True)),
        *((THREAD, 5, 5, False), (STEW, 0, 3, False), (POTION, 10, 0, True), (SWORD, 0, 1, True)),
    ]
    return opened(
        entry("correction", 1, ts=FIRST_BUY, changes=[Correction(298, 0, 10)]),
        entry("purchase", 6, bolts, shown=0),
        entry("purchase", 10, row(at(18, 2, 2), "buy", 6, 3_000, SCALE), hand=Hand((312,), "take")),
        entry(
            "purchase", 14, row(at(18, 4, 40), "buy", 7, 6_650), shown=0, hand=Hand((311,), None)
        ),
        entry("craft", 18, *craft, crafts=3, after=[CLOTHS]),
        replace(entry("merchant", 24, scales), key=SOLD_SCALES),
        replace(entry("merchant", 25, potions, short=True), key=POTIONS),
        entry("sale", 26, leather),
        entry("purchase", 27, row(letter, "buy", 1, 45_000, SWORD, None), questions=[house]),
        entry(
            "sale", 28, row(late, "sell", 1, 120_000, None, cut=6_000), questions=[item], name=owl
        ),
        world=world,
        now=example.NOW,
        first=(
            NewRow(bolts, BOLTS, "", ()),
            NewRow(replace(scales, house=111, qty=6, total=150), SOLD_SCALES, "", ()),
            NewRow(row(at(19, 2, 39), "adjust", 12, 0, LEATHER), LEATHERS, "unknown", ()),
            NewRow(leather, LEATHERS, "", ()),
        ),
        stock=tuple(StockLine(*line, home=111, seen=looked) for line in lines),
        purse=Purse(1_669_280, looked, (PurseLine(ALDA, looked, 1_550_000, 116_280, 3_000),)),
        notes=[
            Note(
                f"lost:AAAA0001-{T0}-29", "deposit", "lost", ALDA, T0 + at(20, 0), BAG, "Bag", 5, 0
            )
        ],
        closed=[Closed(replace(left, key=f"purchase:{tunic}"), "left")],
    )


PLANS = {BOLTS: Plan(81234, "dip")}


def test_the_second_evening_gives_the_example_list() -> None:
    names = {int(sku): item | {"class_id": 7} for sku, item in EXAMPLE["inbox"]["items"].items()}
    o = replace(the_evening(), rev=EXAMPLE["inbox"]["rev"])
    answer = inbox.page(
        o,
        plans=PLANS,
        gaps=[Gap(T0 - 8 * DAY + 180, T0 - 4 * DAY + at(19, 40), 212)],
        bookings=[Booking(BOOKING, when(BOOKED), 1, when(FIRST_BUY))],
        newest=when(T0 + at(21, 14, 2)),
        offered="1.0",
        items=names | {THREAD: names[CLOTH]},  # held, but nothing speaks of it
    )
    sent = json.loads(to_json(answer))
    check(sent, declared("AddonInbox"), "inbox")
    assert sent == EXAMPLE["inbox"]


def test_its_request_gives_the_example_preview() -> None:
    o = the_evening()
    trades = o.source.trades
    # In the order of `fill`: item by item. The page wants the order of time.
    change = LedgerChange(
        rows=[
            NewRow(row(at(18, 29, 59), "adjust", 1, 0), BAGS, "unknown", ()),
            NewRow(row(at(18, 30), "craft_in", 18, 0), BAGS, "", ()),
            NewRow(row(at(19, 2, 39), "adjust", 12, 240, LEATHER), LEATHERS, "unknown", ()),
            NewRow(row(at(19, 2, 40), "sell", 12, 2_400, LEATHER, cut=120), LEATHERS, "", ()),
            NewRow(row(at(18, 30), "craft_out", 3, 0, BAG), BAGS, "", ()),
            NewRow(row(at(18, 41, 7), "vendor_sell", 6, 150, SCALE), SOLD_SCALES, "", ()),
            NewRow(row(at(18, 0, 12), "buy", 10, 9_590, BOLT), BOLTS, "", ()),
            NewRow(row(at(19, 10, 30), "buy", 1, 45_000, SWORD, 117), BLADE, "", ()),
            NewRow(row(at(19, 20, 10), "adjust", 1, 0, 101), OWL, "unknown", ()),
            NewRow(row(at(19, 20, 11), "sell", 1, 120_000, 101, cut=6_000), OWL, "", ()),
            NewRow(row(at(21, 13, 55), "adjust", 3, 450, STEW), "", "stock", ()),
        ],
        update={
            312: replace(trades[312], ts=when(T0 + at(18, 2, 2)), unit_price=500, total=3_000),
            298: replace(trades[298], unit_price=960, total=9_600),
            311: replace(
                trades[311], ts=when(T0 + at(18, 4, 40)), qty=7, unit_price=950, total=6_650
            ),
        },
    )
    names = {int(sku): item for sku, item in EXAMPLE["preview"]["items"].items()}
    sent = json.loads(to_json(inbox.preview(o, change, names)))
    check(sent, declared("AddonPreview"), "preview")
    assert sent == EXAMPLE["preview"]


@pytest.mark.parametrize(
    ("part", "name"),
    [
        ("upload", "AddonUpload"),
        ("booked", "AddonBooked"),
        ("undo1", "AddonUndoRequest"),
        ("undo2", "AddonUndoRequest"),
        ("undone", "AddonUndone"),
        ("refusal", "AddonRefusal"),
        ("answer", "AddonAnswerRefusal"),
    ],
)
def test_the_rest_of_the_example_has_the_types_of_the_page_too(part: str, name: str) -> None:
    check(EXAMPLE[part], declared(name), part)


def test_the_example_request_is_read() -> None:
    check(EXAMPLE["request"], declared("AddonBookRequest"), "request")
    assert inbox.read_request(EXAMPLE["request"], PLANS) == Request(
        answers={
            FIXED: Answer("book"),
            BOLTS: Answer("book", plan=Plan(81234, "dip")),
            SCALES: Answer("book"),
            CLOTHS: Answer("book", hand="take", trade=311),
            BAGS: Answer("book"),
            SOLD_SCALES: Answer("book"),
            POTIONS: Answer("leave"),
            LEATHERS: Answer("book"),
            BLADE: Answer("book", house=117),
            OWL: Answer("book", sku=101),
        },
        costs={(111, LEATHER): 20},
        stock={STEW: StockAnswer("add", 150)},
        wallet=True,
    )


# --- the entries -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("shown", "said"),
    [
        (None, {}),  # 320 for 32,000 and 160 for 16,000: confirmed
        (320, {"letter_units": 320}),  # only 320 for 32,000 so far
        (0, {"letter_units": 0}),  # "no letter seen yet"
    ],
)
def test_a_purchase_says_for_how_many_units_a_letter_was_seen(
    shown: int | None, said: dict[str, int]
) -> None:
    """Section 3.2: 480 for 48,000."""
    assert one(entry("purchase", 1, row(0, "buy", 480, 48_000), shown=shown)) == {
        "key": f"purchase:AAAA0001-{T0}-1",
        "kind": "purchase",
        "guid": ALDA,
        "ts": iso(T0),
        "house_id": 111,
        "sku_id": CLOTH,
        "qty": 480,
        "total": 48_000,
        **said,
    }


def test_a_craft_has_units_of_the_product_and_its_reagents() -> None:
    """Section 3.6: 3 crafts, 15 leather in, 6 out."""
    rows = row(0, "craft_in", 15, 0, LEATHER), row(0, "craft_out", 6, 0, BAG)
    found = one(entry("craft", 1, *rows, crafts=3))
    assert (found["sku_id"], found["qty"], found["total"], found["crafts"]) == (BAG, 6, 0, 3)
    assert found["reagents"] == [{"sku_id": LEATHER, "qty": 15}]


def test_crafts_that_are_one_logged_craft_are_one_entry() -> None:
    """Section 3.9: 10 bags logged once, entries of 4, 3 and 3. Each reagent stands there once."""
    logged = [
        trade(1, 0, "craft_in", 60, 0, batch=1),
        trade(2, 0, "craft_in", 10, 0, sku=THREAD, batch=1),
        trade(3, 0, "craft_out", 10, 0, sku=BAG, batch=1),
    ]
    rows = [
        r
        for i, n in enumerate((4, 3, 3))
        for r in (
            row(i, "craft_in", 6 * n, 0, craft=str(i)),
            row(i, "craft_in", n, 0, THREAD, craft=str(i)),
            row(i, "craft_out", n, 0, BAG, craft=str(i)),
        )
    ]
    p = entry("craft", 1, *rows, crafts=10, hand=Hand((3,), "mine"))
    found = one(p, world=World(trades=logged))
    assert (found["qty"], found["crafts"], found["hand"]["answer"]) == (10, 10, "mine")
    assert found["reagents"] == [{"sku_id": CLOTH, "qty": 60}, {"sku_id": THREAD, "qty": 10}]


def test_purchases_that_are_one_logged_trade_are_one_entry() -> None:
    """Section 3.9: planned 10 at 1,000 each, bought 7 for 6,650 and 3 for 2,940."""
    rows = row(0, "buy", 7, 6_650), row(60, "buy", 3, 2_940)
    p = entry("purchase", 1, *rows, hand=Hand((1,), "take"))
    found = one(p, world=World(trades=[trade(1, 30, "buy", 10, 10_000)]))
    assert (found["qty"], found["total"]) == (10, 9_590)
    logged = {"trade_id": 1, "ts": iso(T0 + 30), "house_id": 111, "sku_id": 1, "qty": 10}
    assert found["hand"] == {"trades": [logged | {"total": 10_000}], "answer": "take"}


def test_a_sale_has_the_cuts_of_its_letters() -> None:
    """Section 3.4: three sales of 33 copper cost 1 + 1 + 1. A cut of 0 is one too."""
    rows = [row(t, "sell", 1, 33, cut=1) for t in range(3)]
    p = entry("sale", 1, *rows, hand=Hand((1,), "take"))
    found = one(p, world=World(trades=[trade(1, 0, "sell", 3, 99, cut=4)]))
    assert (found["qty"], found["total"], found["cut"]) == (3, 99, 3)
    assert one(entry("sale", 1, row(0, "sell", 1, 6)))["cut"] == 0


def test_a_lost_deposit_has_units_and_money() -> None:
    """Section 3.5: 900 paid for 20, 12 came back."""
    found = one(entry("lost", 1, row(0, "deposit_lost", 12, 540)))
    assert (found["qty"], found["total"]) == (12, 540)
    assert found.keys() == {"key", "kind", "guid", "ts", "house_id", "sku_id", "qty", "total"}


def sold(units: int, house: int = 111, key: str = "") -> NewRow:
    """Units at 25 each that a booking of all ticked entries sells to a merchant."""
    key = key or f"merchant:AAAA0001-{T0}-1"
    return NewRow(row(0, "vendor_sell", units, 25 * units, SCALE, house), key, "", ())


def test_a_sale_to_a_merchant_says_how_much_of_it_the_ledger_holds() -> None:
    """Section 3.7: 10 sold at 25 each with 6 held. The ledger decides whose they are, so the
    entry has no house."""
    p = entry("merchant", 1, row(0, "vendor_sell", 10, 250, SCALE, None))
    found = one(p, first=(sold(6),))
    assert (found["house_id"], found["qty"], found["total"], found["held"]) == (None, 10, 250, 6)
    both_houses = sold(4), sold(2, 117), sold(9, key="merchant:another")
    assert one(p, first=both_houses)["held"] == 6


def test_a_sale_to_a_merchant_that_the_ledger_holds_or_nobody_books_says_nothing() -> None:
    p = entry("merchant", 1, row(0, "vendor_sell", 10, 250, SCALE, None))
    assert "held" not in one(p, first=(sold(4), sold(6, 117)))
    assert "held" not in one(replace(p, short=True))  # not ticked, so not in that booking
    assert "held" not in one(p, refused=LedgerError(None, "no"))  # there is no such booking
    purchase = entry("purchase", 1, row(0, "buy", 10, 250))
    assert "held" not in one(purchase, first=(NewRow(row(0, "buy", 6, 150), purchase.key, "", ()),))


def test_the_gold_of_the_visit_does_not_cover_it() -> None:
    p = entry("merchant", 1, row(0, "vendor_sell", 3, 90, SCALE, None), short=True)
    assert one(p)["short"] is True
    assert "short" not in one(replace(p, short=False))


def test_a_sale_to_a_merchant_that_the_ledger_knows_nothing_of_is_not_listed() -> None:
    """Section 3.7: the row stays open and is not listed."""
    loot = entry("merchant", 1, row(0, "vendor_sell", 10, 250, STEW, None))
    other = entry("merchant", 2, row(0, "vendor_sell", 10, 250, SCALE, None))
    answer = listed(opened(loot, other, hidden=(loot.key,)))
    assert [e["key"] for e in answer["entries"]] == [other.key]
    assert answer["items"].keys() == {str(SCALE)}


def test_a_correction_is_the_difference_and_the_trade_as_it_is_now() -> None:
    """Sections 3.2 and 3.7. A sale to a merchant can lie on two houses."""
    world = World(
        trades=[
            trade(39, -DAY, "buy", 20, 2_000, sku=SCALE),
            trade(40, 0, "vendor_sell", 4, 100, sku=SCALE, house=117),
            trade(41, 0, "vendor_sell", 6, 150, sku=SCALE),
        ]
    )
    changes = [Correction(40, -4, -100), Correction(41, -1, -25)]
    found = one(entry("correction", 1, changes=changes, short=True), world=world)
    assert (found["house_id"], found["sku_id"]) == (117, SCALE)
    assert (found["qty"], found["total"]) == (-5, -125)
    now = {"trade_id": 40, "ts": iso(T0), "side": "vendor_sell", "house_id": 117, "sku_id": SCALE}
    assert found["trade"] == now | {"qty": 4, "total": 100}
    assert found["short"] is True


def test_a_trade_logged_by_hand_that_fits_is_named_whole_and_of_the_others_the_first_five() -> None:
    logged = [trade(i, i, "buy", 3, 100) for i in range(1, 8)]
    p = entry("purchase", 1, row(0, "buy", 21, 700), seen=T0, hand=Hand(tuple(range(1, 8)), "take"))
    world = World(trades=logged)
    assert [t["trade_id"] for t in one(p, world=world)["hand"]["trades"]] == [1, 2, 3, 4, 5, 6, 7]
    p = replace(p, hand=Hand((7, 1, 6, 2, 5, 3, 4), None))
    found = one(p, world=world)["hand"]
    assert ([t["trade_id"] for t in found["trades"]], found["answer"]) == ([7, 1, 6, 2, 5], None)


def test_the_same_cause_is_asked_once() -> None:
    """Section 4. The questions stand in the order of the first entry that asks."""

    def house(t: int) -> Question:
        return Question("house:AAAA0001-1-2", "house", (111, 117), ALDA, T0 + t, "Cloth")

    def item(t: int) -> Question:
        return Question("sku:tunic of the owl:101,102", "sku", (101, 102), ALDA, T0 + t, "Tunic")

    entries = [
        entry("purchase", 1, row(1, "buy", 1, 100), questions=[]),
        entry("purchase", 2, row(2, "buy", 1, 100, house=None), questions=[house(2)]),
        entry("sale", 3, row(3, "sell", 1, 100, None), questions=[item(3)], name="Tunic"),
        entry("purchase", 4, row(4, "buy", 1, 100, house=None), questions=[house(4)]),
        entry(
            "sale", 5, row(5, "sell", 1, 100, None, None), questions=[house(5), item(5)], name="T"
        ),
    ]
    answer = listed(opened(*entries))
    assert [(q["id"], q["ts"]) for q in answer["questions"]] == [
        ("house:AAAA0001-1-2", iso(T0 + 2)),
        ("sku:tunic of the owl:101,102", iso(T0 + 3)),
    ]
    assert [e.get("questions") for e in answer["entries"]] == [
        None,
        ["house:AAAA0001-1-2"],
        ["sku:tunic of the owl:101,102"],
        ["house:AAAA0001-1-2"],
        ["house:AAAA0001-1-2", "sku:tunic of the owl:101,102"],
    ]


def test_what_is_asked_is_null_in_the_entry() -> None:
    """One of several purchases that are one logged trade is enough. The letter's name for the
    goods stands there only while nobody knows what they are."""
    asked = entry("sale", 1, row(0, "sell", 1, 100, None, None), name="Tunic of the Owl")
    found = one(asked)
    assert (found["house_id"], found["sku_id"], found["name"]) == (None, None, "Tunic of the Owl")
    several = row(0, "buy", 1, 100), row(1, "buy", 1, 100, None, None)
    found = one(entry("purchase", 1, *several, name="Cloth"))
    assert (found["house_id"], found["sku_id"], found["name"]) == (None, None, "Cloth")
    known = one(entry("sale", 1, row(0, "sell", 1, 100, house=None), name="Cloth"))
    assert (known["house_id"], known["sku_id"], "name" in known) == (None, CLOTH, False)


def test_a_question_without_choices_is_one_too() -> None:
    """Section 2: without such an item the user searches for it."""
    q = Question("sku:elvenklinge:", "sku", (), ALDA, T0, "Elvenklinge")
    p = entry("sale", 1, row(0, "sell", 1, 100, None), questions=[q], name="Elvenklinge")
    answer = listed(opened(p))
    assert answer["questions"][0]["choices"] == []
    assert answer["items"] == {}


def test_an_entry_names_what_comes_before_it() -> None:
    """Section 3.8: an open purchase or craft of what it takes."""
    p = entry("sale", 2, row(0, "sell", 1, 100), after=["purchase:a", "craft:b"])
    assert one(p)["after"] == ["purchase:a", "craft:b"]
    assert "after" not in one(replace(p, after=[]))


def test_a_plan_is_offered_and_never_linked_by_itself() -> None:
    """Section 3.10."""
    p = entry("purchase", 1, row(0, "buy", 10, 9_590))
    o = opened(p)
    plans = {p.key: Plan(5, "dip"), "purchase:another": Plan(6, "route")}
    (found,) = listed(o, plans=plans)["entries"]
    assert found["plan"] == {"opp_id": 5, "strategy": "dip"}
    assert "plan" not in one(p)
    body = {"rev": o.rev, "answers": {p.key: {"do": "book"}}, "costs": {}, "stock": {}}
    assert inbox.read_request(body | {"wallet": False}, plans).answers[p.key].plan is None


# --- no purchase known, and a refusal ----------------------------------------------------


def lacks(key: str, units: int, why: Any = "unknown", house: int = 111, cost: int = 0) -> NewRow:
    side = "adjust" if why == "unknown" else "buy"
    return NewRow(row(0, side, units, cost * units, LEATHER, house), key, why, ())


def test_units_without_a_purchase_are_one_line_per_item() -> None:
    """Section 3.8: 'No purchase known: 12 Rugged Leather'."""
    first = (
        lacks("sale:a", 5),
        lacks("craft:b", 7),
        lacks("sale:c", 2, house=117),  # the cost is typed per house
        lacks("craft:d", 40, "vendor"),  # a reagent on the vendor list
        lacks("", 3),  # of a trade that is booked already: no cost can be typed for it
    )
    assert listed(opened(first=first))["unknown"] == [
        {"house_id": 111, "sku_id": LEATHER, "qty": 12},
        {"house_id": 117, "sku_id": LEATHER, "qty": 2},
    ]


def test_a_refused_booking_names_the_trade() -> None:
    """Section 3.8: usually the same sale is then in the ledger twice."""
    world = World(trades=[trade(304, 0, "buy", 8, 800), trade(305, 720, "sell", 8, 9_000)])
    refused = LedgerError(305, "a trade logged by hand would lack 3 units")
    answer = listed(opened(world=world, refused=refused))
    named = {"trade_id": 305, "ts": iso(T0 + 720), "side": "sell", "house_id": 111, "sku_id": CLOTH}
    assert answer["refused"] == {
        "error": "a trade logged by hand would lack 3 units",
        "trade": named | {"qty": 8, "total": 9_000},
    }
    assert answer["items"].keys() == {str(CLOTH)}
    assert answer["unknown"] == []
    source = opened(world=world).source
    assert json.loads(to_json(inbox.refusal(source, refused))) == answer["refused"]
    for nameless in (LedgerError(None, "no"), LedgerError(999, "no")):  # no trade that is there
        assert inbox.refusal(source, nameless) == {"error": "no", "trade": None}


# --- stock and gold ----------------------------------------------------------------------


def test_only_lines_that_differ_are_listed() -> None:
    """Section 5: 30 on Alliance and 10 on Blackwater, 27 in the game. An item with an open entry
    shows its numbers and says so."""
    lines = (
        StockLine(CLOTH, 40, 27, False, 111, T0),
        StockLine(LEATHER, 20, 20, False, 111, T0),
        StockLine(BAG, 40, 0, True, 111, T0),
        StockLine(SCALE, 10, 10, True, 111, T0),
    )
    answer = listed(opened(stock=lines))
    assert answer["stock"] == [
        {"sku_id": CLOTH, "ledger": 40, "game": 27},
        {"sku_id": BAG, "ledger": 40, "game": 0, "open": True},
    ]
    assert answer["stock_equal"] == 2
    assert answer["items"].keys() == {str(CLOTH), str(BAG)}


def test_the_gold_names_each_character_with_its_last_look() -> None:
    """Section 5: 120 g and 35 g, 8 g in letters, 30 s in deposits: 163 g 30 s."""
    lines = PurseLine(ALDA, T0, 1_200_000, 80_000, 3_000), PurseLine(BERT, 0, 350_000, 0, 0)
    gold = listed(opened(purse=Purse(1_633_000, T0, lines)))["gold"]
    assert (gold["copper"], gold["ts"]) == (1_633_000, iso(T0))
    assert gold["characters"] == [
        {"guid": ALDA, "ts": iso(T0), "gold": 1_200_000, "letters": 80_000, "deposits": 3_000},
        {"guid": BERT, "ts": None, "gold": 350_000, "letters": 0, "deposits": 0},
    ]
    assert listed(opened())["gold"] is None


@pytest.mark.parametrize(("entered", "proposed"), [(-1, True), (0, False), (1, False)])
def test_the_gold_is_proposed_again_when_a_look_is_newer_than_the_wallet(
    entered: int, proposed: bool
) -> None:
    world = World()
    world.wallet = 1_500_000, T0 + entered
    gold = listed(opened(world=world, purse=Purse(1_633_000, T0, ())))["gold"]
    assert (gold is not None) == proposed


# --- the characters and how complete it is -----------------------------------------------


def test_the_characters_with_their_last_looks() -> None:
    """Section 5: the time of each look, what was never read, and what did not fit."""
    looked = Play(guid=BERT)
    looked.look(10, gold=5)
    looked.look(20, bags=[])
    looked.look(30, bank=[])
    looked.look(40, mail=[], more=7)
    foreign = Play(guid=ORK, db="CCCC0001", name="Fremder Spieler")
    world = World(looked, foreign, Play(db="BBBB0001"))
    world.characters[ORK] = replace(world.characters[ORK], include=False)
    ork, alda, bert = listed(opened(world=world))["characters"]  # by name, all of the user's
    assert alda == {
        "guid": ALDA,
        "name": "Testalda Beispiel",
        "faction": "Alliance",
        "house_id": 111,
        "include": True,
        "gold_ts": None,
        "bags_ts": None,
        "bank_ts": None,
        "mail_ts": None,
        "more": 0,
    }
    assert [bert[f"{part}_ts"] for part in ("gold", "bags", "bank", "mail")] == [
        iso(T0 + t) for t in (10, 20, 30, 40)
    ]
    assert bert["more"] == 7
    assert (ork["name"], ork["house_id"], ork["include"]) == ("Fremder Spieler", 114, False)


def test_a_look_at_the_mailbox_can_lack_what_did_not_fit() -> None:
    """Any field of a state may be missing (section 1)."""
    world = World(Play())
    world.characters[ALDA] = replace(world.characters[ALDA], state={"mail": {"t": T0}})
    (alda,) = listed(opened(world=world))["characters"]
    assert (alda["mail_ts"], alda["more"]) == (iso(T0), 0)


def test_the_version_is_that_of_the_newest_session_of_an_included_character() -> None:
    old, new = Play(-DAY, addon="1.0"), Play(0, addon="1.1", db="BBBB0001")
    off = Play(HOUR, ORK, "CCCC0001", addon="1.2")
    foreign = Play(2 * HOUR, "Player-1-0000000F", "DDDD0001", addon="1.3")
    world = World(new, old, off, foreign)
    world.characters[ORK] = replace(world.characters[ORK], include=False)
    del world.characters["Player-1-0000000F"]  # only its header is stored
    o = opened(world=world)
    assert listed(o, offered="1.4")["version"] == {"yours": "1.1", "offered": "1.4"}
    assert listed(opened())["version"] == {"yours": None, "offered": None}
    silent = opened(world=World(old, Play(0, addon=None)))
    assert listed(silent)["version"]["yours"] is None


def test_the_periods_of_which_records_are_missing() -> None:
    gaps = [Gap(T0, T0 + DAY, 3), Gap(T0 + 3 * DAY, T0 + 4 * DAY, 1)]
    assert listed(opened(), gaps=gaps)["missing"] == [
        {"from": iso(T0), "to": iso(T0 + DAY), "records": 3},
        {"from": iso(T0 + 3 * DAY), "to": iso(T0 + 4 * DAY), "records": 1},
    ]


def test_the_time_since_when_the_records_are_complete() -> None:
    """Section 1, "Memory": said only when content was dropped for want of room."""
    assert listed(opened())["complete_from"] is None  # 80 days
    dropped = NOW - 80 * DAY + 1
    assert listed(opened(since=dropped))["complete_from"] == iso(dropped)


def test_the_rest_of_the_file_is_still_to_come() -> None:
    """Section 5: looked at more than ten minutes after the newest record here."""
    play = Play()
    play.open(0)
    play.look(601, gold=5)
    assert listed(opened(world=World(play)))["behind"] is True
    play.look(600, gold=5)
    assert listed(opened(world=World(play)))["behind"] is False


def test_the_newest_record_and_the_last_bookings() -> None:
    newest = datetime(2026, 12, 28, 21, 14, 2, tzinfo=UTC)
    bookings = [Booking(8, newest, 42, newest), Booking(7, newest - timedelta(days=1), 1, newest)]
    answer = listed(opened(), newest=newest, bookings=bookings)
    assert answer["addon_ts"] == "2026-12-28T21:14:02Z"
    assert answer["bookings"] == [
        {"booking": 8, "at": "2026-12-28T21:14:02Z", "entries": 42},
        {"booking": 7, "at": "2026-12-27T21:14:02Z", "entries": 1},
    ]
    assert listed(opened())["addon_ts"] is None


# --- what is not booked ------------------------------------------------------------------


def note(n: int, t: int, reason: Reason = "item", sku: int | None = None) -> Note:
    return Note(f"sale:AAAA0001-{T0}-{n}", reason, "sale", ALDA, T0 + t, sku, "Sword", 1, 5_000)


@pytest.mark.parametrize("reason", get_args(Reason))
def test_what_is_not_booked_has_its_reason(reason: Reason) -> None:
    """Section 3.11."""
    answer = listed(opened(notes=[note(1, 0, reason, SWORD)]))
    assert answer["not_booked"] == [
        {
            "key": f"sale:AAAA0001-{T0}-1",
            "reason": reason,
            "kind": "sale",
            "guid": ALDA,
            "ts": iso(T0),
            "sku_id": SWORD,
            "name": "Sword",
            "qty": 1,
            "total": 5_000,
        }
    ]
    assert answer["not_booked_total"] == 1


def test_what_was_left_out_or_deleted_stands_there_too() -> None:
    """Section 4: with "Put back". The newest come first, whatever they are."""
    left = entry("sale", 1, row(10, "sell", 2, 100, None, cut=5), name="Tunic of the Owl")
    made = row(30, "craft_in", 15, 0, LEATHER), row(30, "craft_out", 6, 0, BAG)
    answer = listed(
        opened(
            notes=[note(4, 0), note(5, 20)],
            closed=[Closed(left, "left"), Closed(entry("craft", 2, *made, crafts=3), "deleted")],
        )
    )
    fields = "reason", "kind", "sku_id", "name", "qty", "total"
    assert [tuple(line[f] for f in fields) for line in answer["not_booked"]] == [
        ("deleted", "craft", BAG, None, 6, 0),
        ("item", "sale", None, "Sword", 1, 5_000),
        ("left", "sale", None, "Tunic of the Owl", 2, 100),
        ("item", "sale", None, "Sword", 1, 5_000),
    ]
    assert answer["not_booked_total"] == 4


def test_a_correction_that_was_left_out_is_listed_when_it_would_change_something() -> None:
    world = World(trades=[trade(298, 0, "buy", 10, 9_590)])

    def closed(n: int, *changes: Correction) -> Closed:
        return Closed(entry("correction", n, changes=list(changes)), "left")

    same = [closed(1), closed(2, Correction(298, 0, 0))]
    more = [closed(3, Correction(298, 0, 10)), closed(4, Correction(298, -2, 0))]
    answer = listed(opened(world=world, closed=same + more))
    lines = [(x["key"][-1], x["sku_id"], x["qty"], x["total"]) for x in answer["not_booked"]]
    assert lines == [("3", CLOTH, 0, 10), ("4", CLOTH, -2, 0)]
    assert answer["not_booked_total"] == 2


def test_the_newest_200_and_what_somebody_would_look_for() -> None:
    """Older ones are cut, but not what can be put back and not what an entry waits for."""
    notes = [note(n, -n) for n in range(1, 251)]
    old = [Closed(entry("purchase", n, row(-n, "buy", 1, 1)), "left") for n in (300, 301)]
    waits = entry("sale", 400, row(0, "sell", 1, 100), after=[notes[219].key, "purchase:x"])
    answer = listed(opened(waits, notes=notes, closed=old))
    numbers = [int(x["key"].rsplit("-", 1)[1]) for x in answer["not_booked"]]
    assert numbers == [*range(1, 201), 220, 300, 301]
    assert answer["not_booked_total"] == 252


# --- the names of the items --------------------------------------------------------------


def test_every_item_the_list_speaks_of_has_its_name_and_no_other() -> None:
    world = World(
        trades=[trade(1, 0, "buy", 5, 100, sku=THREAD), trade(2, 9, "buy", 1, 1, sku=BOLT)]
    )
    asks = Question("sku:tunic:101,102", "sku", (101, 102), ALDA, T0, "Tunic")
    made = row(0, "craft_in", 5, 0, LEATHER), row(0, "craft_out", 1, 0, BAG)
    o = opened(
        entry("craft", 1, *made, crafts=1),
        entry(
            "sale", 2, row(0, "sell", 1, 1, None), questions=[asks], name="T", hand=Hand((1,), None)
        ),
        world=world,
        stock=(StockLine(STEW, 0, 3, False, 111, T0), StockLine(POTION, 1, 1, False, 111, T0)),
        notes=[note(3, 0, sku=SWORD), note(4, 0)],
        first=(NewRow(row(0, "adjust", 1, 0, SCALE), "sale:x", "unknown", ()),),
    )
    named = {LEATHER, BAG, 101, 102, THREAD, STEW, SWORD, SCALE}
    assert inbox.skus(o) == named
    assert listed(o)["items"].keys() == {str(sku) for sku in named}


def test_the_fields_of_an_item() -> None:
    items = {101: FIELDS[101], CLOTH: FIELDS[CLOTH] | {"name": None, "quality": None, "icon": None}}
    o = opened(notes=[note(1, 0, sku=101), note(2, 0, sku=CLOTH)])
    page = inbox.page(o, plans={}, gaps=[], bookings=[], newest=None, offered=None, items=items)
    assert page["items"]["101"] == {
        "item_id": TUNIC,
        "name": "Tunic",
        "suffix_name": "of Agility",
        "bonus_key": "12728",
        "quality": 1,
        "icon": "inv_misc_bag_10_blue",
    }
    assert page["items"]["1"]["name"] == "item 1"  # its name has not come yet


# --- the preview -------------------------------------------------------------------------


def test_the_rows_of_the_dry_run_say_why_they_are_written() -> None:
    """Section 3.8: 5 held on Alliance and 4 on Blackwater, a sale of 12 on Alliance for 2,400.
    Of a trade that is in the ledger already the row has no entry."""
    held = [trade(1, -DAY, "buy", 5, 500), trade(2, -DAY, "buy", 4, 360, house=117)]
    sale = f"sale:AAAA0001-{T0}-1"
    change = LedgerChange(
        rows=[
            NewRow(row(0, "sell", 12, 2_400, cut=120), sale, "", ()),
            NewRow(row(-1, "move", 4, 0, house=117, to_house=111, source=GUESS), sale, "move", ()),
            NewRow(row(-1, "adjust", 3, 0, source=GUESS), sale, "unknown", ()),
            NewRow(row(-2, "buy", 5, 50, THREAD, source=GUESS), "", "vendor", ()),
            NewRow(row(-3, "buy", 5, 50, THREAD), "craft:x", "merchant", ()),
            NewRow(row(1, "adjust", -2, 100, source="form"), "", "stock", ()),
        ]
    )
    answer = previewed(World(trades=held), change)
    assert [(r["ts"], r["side"], r["qty"], r.get("key"), r.get("why")) for r in answer["rows"]] == [
        (iso(T0 - 3), "buy", 5, "craft:x", "merchant"),
        (iso(T0 - 2), "buy", 5, None, "vendor"),
        (iso(T0 - 1), "move", 4, sale, "move"),
        (iso(T0 - 1), "adjust", 3, sale, "unknown"),
        (iso(T0), "sell", 12, sale, None),
        (iso(T0 + 1), "adjust", -2, None, "stock"),
    ]
    move, sell = answer["rows"][2], answer["rows"][4]
    assert (move["house_id"], move["to_house"], sell["cut"]) == (117, 111, 120)
    assert [r for r in answer["rows"] if "to_house" in r] == [move]
    assert [r for r in answer["rows"] if "cut" in r] == [sell]


def test_the_field_for_the_cost_stays_while_it_is_typed() -> None:
    """Section 3.8: 200 Runecloth, 20 s typed as cost of one."""
    typed = replace(lacks("sale:a", 200, cost=2_000).row, source="form")
    change = LedgerChange(rows=[NewRow(typed, "sale:a", "unknown", ())])
    answer = previewed(World(), change)
    assert answer["unknown"] == [{"house_id": 111, "sku_id": LEATHER, "qty": 200}]
    assert answer["rows"][0]["total"] == 400_000


def test_a_row_that_is_made_again_as_it_was_is_no_news() -> None:
    """Every booking makes the guesses again (3.8). Equal rows are set off one against one."""
    trades = [trade(i, 0, "adjust", 3, 0, source=GUESS, note="gathered") for i in (1, 2, 3)]
    again = NewRow(row(0, "adjust", 3, 0, source=GUESS, note="gathered"), "", "unknown", ())
    answer = previewed(World(trades=trades), LedgerChange(rows=[again, again], delete={1, 2, 3}))
    assert (answer["rows"], [t["qty"] for t in answer["deleted"]]) == ([], [3])
    answer = previewed(World(trades=trades), LedgerChange(rows=[again, again], delete={2}))
    assert (len(answer["rows"]), answer["deleted"]) == (1, [])


@pytest.mark.parametrize(
    "other",
    [
        {"ts": T0 + 1},
        {"house": 117},
        {"to_house": 117},
        {"sku": LEATHER},
        {"side": "buy"},
        {"qty": 4},
        {"total": 1},
        {"source": "form"},
        {"note": "stock count"},
    ],
    ids=lambda other: next(iter(other)),
)
def test_a_row_that_comes_back_different_is_shown_and_so_is_the_old_one(other: Any) -> None:
    same = row(0, "adjust", 3, 0, source=GUESS, note="no purchase known")
    world = World(trades=[same.trade(1)])

    def seen(r: Row) -> tuple[int, int]:
        answer = previewed(world, LedgerChange(rows=[NewRow(r, "", "unknown", ())], delete={1}))
        return len(answer["rows"]), len(answer["deleted"])

    assert seen(same) == (0, 0)
    assert seen(replace(same, **other)) == (1, 1)


def test_trades_that_change_and_go_stand_in_the_order_of_time() -> None:
    trades = [
        trade(1, 50, "buy", 10, 9_590),
        trade(2, 40, "sell", 1, 100, cut=5),
        trade(3, 30, "buy", 5, 500),
        trade(4, 20, "buy", 5, 500),
        trade(5, 10, "adjust", 5, 0),
    ]
    change = LedgerChange(
        update={
            1: replace(trades[0], total=9_600, unit_price=960),
            2: replace(trades[1], cut=4),  # a change that only the profit shows
            3: trades[2],  # taken by an entry that says the same
        },
        delete={4, 5},
    )
    answer = previewed(World(trades=trades), change)
    changed = [(c["before"]["trade_id"], c["after"]["total"]) for c in answer["changed"]]
    assert changed == [(2, 100), (1, 9_600)]
    assert [t["trade_id"] for t in answer["deleted"]] == [5, 4]


def test_a_refused_dry_run_holds_the_refusal_alone() -> None:
    world = World(trades=[trade(305, 0, "buy", 8, 9_000)])
    answer = previewed(world, LedgerError(305, "a trade logged by hand would lack 3 units"))
    assert answer["refused"]["trade"]["trade_id"] == 305
    assert answer["items"].keys() == {str(CLOTH)}
    assert not any(answer[part] for part in ("rows", "changed", "deleted", "unknown"))


# --- the answers -------------------------------------------------------------------------

BODY: dict[str, Any] = {
    "rev": "0123456789abcdef",
    "answers": {
        "purchase:a": {"do": "book", "house_id": 117, "sku_id": 1, "hand": "take", "row": 311},
        "purchase:b": {"do": "book", "opp_id": 81234},
        "sale:c": {"do": "leave"},
    },
    "costs": {"111:2": 20, "117:2": 0},
    "stock": {"60": {"do": "add", "cost": 150}, "4": {"do": "lost"}, "5": {"do": "used"}},
    "wallet": False,
}
OFFERED = {"purchase:b": Plan(81234, "dip"), "purchase:d": Plan(5, "route")}


def test_what_is_not_answered_is_not_in_the_request() -> None:
    """Section 4: a key that is missing stays open. A cost of 0 is the same as none, and what is
    added without a cost is free."""
    assert inbox.read_request(BODY, OFFERED) == Request(
        answers={
            "purchase:a": Answer("book", house=117, sku=1, hand="take", trade=311),
            "purchase:b": Answer("book", plan=Plan(81234, "dip")),
            "sale:c": Answer("leave"),
        },
        costs={(111, 2): 20},
        stock={60: StockAnswer("add", 150), 4: StockAnswer("lost"), 5: StockAnswer("used")},
        wallet=False,
    )
    alone = {"rev": "", "answers": {}, "costs": {}, "stock": {}, "wallet": True}
    assert inbox.read_request(alone, {}) == Request({}, {}, {}, True)


@pytest.mark.parametrize("hand", ["take", "mine", "both"])
def test_each_answer_about_a_trade_logged_by_hand(hand: str) -> None:
    body = BODY | {"answers": {"sale:a": {"do": "book", "hand": hand}}}
    assert inbox.read_request(body, {}).answers["sale:a"].hand == hand


@pytest.mark.parametrize(
    ("key", "opp_id"),
    [("purchase:b", 5), ("purchase:x", 5), ("purchase:d", 81234)],
    ids=["another plan", "no plan", "the plan of another entry"],
)
def test_a_plan_that_was_not_offered_is_refused_with_the_entry(key: str, opp_id: int) -> None:
    body = BODY | {"answers": {key: {"do": "book", "opp_id": opp_id}}}
    with pytest.raises(AnswerError, match=r"^this plan does not belong to the entry$") as refused:
        inbox.read_request(body, OFFERED)
    assert refused.value.key == key


@pytest.mark.parametrize(
    ("change", "text"),
    [
        ({"answers": {"a": {}}}, "an answer lacks do"),
        ({"answers": {"a": {"do": "sell"}}}, "do must be one of: book, leave"),
        (
            {"answers": {"a": {"do": "book", "hand": "keep"}}},
            "hand must be one of: take, mine, both",
        ),
        (
            {"answers": {"a": {"do": "book", "house": 111}}},
            "an answer has a field that is not known",
        ),
        ({"answers": {"a": {"do": "book", "house_id": True}}}, "house_id must be a whole number"),
        (
            {"answers": {"a": {"do": "book", "house_id": 0}}},
            "house_id must be a whole number from 1",
        ),
        ({"answers": {"a": {"do": "book", "house_id": 2**31}}}, "house_id must be a whole number"),
        ({"answers": {"a": {"do": "book", "sku_id": 2**31}}}, "sku_id must be a whole number"),
        ({"answers": {"a": {"do": "book", "row": 2**63}}}, "row must be a whole number"),
        ({"answers": {"a": {"do": "book", "opp_id": 2**63}}}, "opp_id must be a whole number"),
        ({"answers": [{"do": "book"}]}, "answers must be an object"),
        ({"costs": {"111:2": -1}}, "a cost must be a whole number from 0 to 4000000000"),
        ({"costs": {"111:2": 4 * 10**9 + 1}}, "a cost must be a whole number from 0 to 4000000000"),
        ({"stock": {"60": {"do": "add", "cost": 10**10}}}, "a cost must be a whole number"),
        ({"stock": {"60": {"do": "book"}}}, "do must be one of: used, lost, add"),
        ({"stock": {"60": {"cost": 1}}}, "a stock answer lacks do"),
        ({"wallet": 1}, "wallet must be true or false"),
        ({"gold": True}, "the body has a field that is not known"),
    ],
)
def test_a_wrong_answer_is_refused_with_a_text(change: dict[str, Any], text: str) -> None:
    with pytest.raises(ValueError, match=f"^{re.escape(text)}") as refused:
        inbox.read_request(BODY | change, OFFERED)
    assert not isinstance(refused.value, AnswerError)


@pytest.mark.parametrize("field", ["rev", "answers", "costs", "stock", "wallet"])
def test_a_body_without_one_of_its_fields_is_none(field: str) -> None:
    body = {name: value for name, value in BODY.items() if name != field}
    with pytest.raises(ValueError, match=f"^the body lacks {field}$"):
        inbox.read_request(body, OFFERED)


@pytest.mark.parametrize(
    "name",
    [
        *("", "111", "111:", ":2", "111:2:3", "a:b", "-1:2", "1.0:2", "\u0661:2"),
        *("111:2 ", "111 :2", "111:2\n", "0111:2", "111:02", "111:0", "0:2"),
        *("111:99999999999", "123456:2"),
    ],
)
def test_a_cost_belongs_to_a_house_and_an_item(name: str) -> None:
    with pytest.raises(ValueError, match=r"^costs must be named"):
        inbox.read_request(BODY | {"costs": {name: 20}}, OFFERED)


@pytest.mark.parametrize(
    "name", ["", "x", "1.0", "-60", "060", "0", "60 ", "99999999999", "\u0666"]
)
def test_a_stock_answer_belongs_to_an_item(name: str) -> None:
    with pytest.raises(ValueError, match=r"^stock answers must be named"):
        inbox.read_request(BODY | {"stock": {name: {"do": "lost"}}}, OFFERED)


NONSENSE: list[Any] = [
    *(None, True, False, 0, 1, -1, 1.0, 1.5, 2**63, 10**40),
    *("", "x", "book", "117", [], ["book"], [[]], {}, {"": ""}, {"do": "book"}),
    *({"do": {"do": {"do": "book"}}}, {"111:2": 20}, {"60": {"do": "add"}}, {"60": [{"a": {}}]}),
]


def places(value: Any, path: tuple[str, ...] = ()) -> Iterator[tuple[str, ...]]:
    """Every place in a body."""
    yield path
    if isinstance(value, dict):
        for name, inner in value.items():
            yield from places(inner, (*path, name))


def is_typed(body: Any) -> bool:
    try:
        check(body, declared("AddonBookRequest"), "body")
    except AssertionError:
        return False
    return True


# The route compares `rev` before it asks for the rest.
@pytest.mark.parametrize(
    "path", [path for path in places(BODY) if path != ("rev",)], ids=lambda path: "/".join(path)
)
def test_nonsense_in_any_place_is_an_error_with_a_text(path: tuple[str, ...]) -> None:
    """Nothing that is no `AddonBookRequest` gets through, and no other error comes out."""
    for nonsense in NONSENSE:
        around: Any = {"body": deepcopy(BODY)}
        *way, last = "body", *path
        place = around
        for name in way:
            place = place[name]
        place[last] = nonsense
        body = around["body"]
        try:
            inbox.read_request(body, OFFERED)
        except ValueError as refused:
            assert str(refused)
        else:
            assert is_typed(body), nonsense
