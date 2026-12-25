"""P18: all readers together, and what waits for what (spec 13 sections 3, 3.8, 4 and 9)."""

from __future__ import annotations

import random
import time
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, get_args

import pytest

from fah.addon.chunks import HEADER, KINDS, NEEDED
from fah.addon.interpret import interpret
from fah.addon.model import (
    Catalogue,
    Hand,
    Interpretation,
    Link,
    Proposal,
    Reason,
    Session,
    Source,
    Stored,
)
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
    SCALE,
    STEW,
    SWORD,
    T0,
    THREAD,
    Play,
    World,
    trade,
)

STRANGE = 777  # an item that the tool has never seen
BAGS, OTHERS, EMPTY, SECRET, NEW = 7, 8, 9, 10, 11  # recipes


def alda() -> Play:
    """An evening in which every kind of record, of entry and of reason occurs."""
    p = Play()
    p.recipe(0, BAGS, BAG, 1, [(CLOTH, 4)])
    p.add(0, "recipe", spell=OTHERS, need=[[CLOTH, 2]])  # and nobody sees what it makes
    p.recipe(0, EMPTY, BAG, 1, [])
    p.add(0, "recipe", spell=SECRET, item=BAG, makes=1, need=[[CLOTH, 4], [None, 2]])
    p.recipe(0, NEW, STRANGE, 1, [(CLOTH, 1)])
    p.open(10, fac="Alliance", probe=[1, 2, 3])
    p.buy(20, 20, 18_000)
    p.add(30, "buy", item=LEATHER, qty=5)  # never answered
    p.add(30, "quote", unit=100, total=500)
    p.add(31, "buy_yes", item=LEATHER, qty=5)
    p.add(70, "buy", item=LEATHER, qty=6)  # bought at a price nobody saw
    p.add(71, "buy_yes", item=LEATHER, qty=6)
    p.add(71, "quote_no")
    p.add(72, "buy_ok")
    p.add(80, "buy", item=LEATHER, qty=7)
    p.add(80, "quote", unit=100, total=700)
    p.add(81, "buy_yes", item=LEATHER, qty=7)
    p.add(82, "buy_no")
    p.buy(85, 3, 300, STRANGE)
    p.bid(90, 77, 12_000, 12_000)
    p.post(100, 1, 9_000, SWORD, [501], dep=300)
    p.post(110, 10, 500, SCALE, [502], dep=90)
    p.post(120, 1, 8_000, BAG, bid=6_000, dep=60)
    p.add(120, "post_ask")
    p.post(121, 1, 8_000, BAG, [503], kind="post_yes", bid=6_000, dep=60)
    p.post(125, 5, 400, BOLT)
    p.add(125, "post_ask")
    p.post(126, 5, 400, BOLT, [504], kind="post_yes")
    p.post(130, 5, 400, BOLT)
    p.add(131, "post_no")
    p.post(140, 5, 400, BOLT)
    p.add(141, "refused", code=5)
    p.own(150, 501, 1, 9_000, 80_000, SWORD)
    p.own(150, 502, 3, 1_500, None, SCALE, sold=1)
    p.own(150, 503, 1, 8_000, 80_000, bid=6_500, item=BAG)
    p.add(160, "notice", what=4, id=501)
    p.add(170, "cancel", id=502, cost=0)
    p.add(171, "gone", id=502)
    p.close(180)
    house: dict[str, Any] = {"from": "Alliance Auction House"}
    p.taken(400, p.sold(400, 200, 1, 9_000, item=SWORD, buyout=9_000, dep=300, **house))
    p.sold(400, 169, 3, 1_500, item=SCALE)
    p.back(400, 172, 7, SCALE, "cancelled")
    p.won(400, 21, 20, 18_000)
    p.back(400, 210, 4, LEATHER)  # posted before the addon was there
    p.sold(400, 220, 2, 800, item=BOLT, type="seller_temp_invoice")
    p.letter(400, 230, what="won", type="buyer", name="Cloth", count=5, bid=4_000, part=1)
    p.letter(400, 240, what="outbid", name="Bag")
    p.cast(500, BAGS, 1)
    p.cast(503, BAGS, 1, back=[(CLOTH, 1)])
    p.add(504, "made", item=STEW, qty=1, extra=1)
    p.add(505, "made", item=SWORD, qty=1, ench=1)
    p.cast(510, OTHERS)
    p.cast(520, EMPTY, 1)
    p.cast(530, SECRET, 1)
    p.cast(540, BAGS, 1, STEW)
    p.cast(550, NEW, 1, STRANGE)
    p.shop(
        700,
        (SWORD, -1, 5_000, 0, 0),
        (THREAD, 20, 2, 10, 1),
        (POTION, -2, 0, 0, 0),  # nobody paid for them
    )
    p.add(710, "gold", gold=1_000)
    p.add(711, "error", where="own", text="no answer")
    p.add(720, "end")
    p.look(720, gold=1_000, bags=[(BAG, 3)])
    return p


def bert() -> Play:
    """Another character on another computer at the same time."""
    p = Play(5, BERT, "BBBB0002")
    p.open(50, npc=1, maps=None)  # nobody knows where
    p.buy(60, 10, 900, LEATHER)
    p.close(65)
    p.shop(300, (THREAD, 5, 2, 10, 1))
    p.sold(600, 580, 4, 500, item=LEATHER)
    p.sold(600, 590, 1, 700, name="Thing of nobody")
    return p


def evening() -> World:
    held = [trade(1, -HOUR, "buy", 5, 500, sku=POTION, source="csv")]
    return World(alda(), bert(), trades=held)


def said(found: Interpretation) -> list[tuple[int, str, str, list[tuple[Any, ...]]]]:
    return [
        (p.ts - T0, p.guid[-1], p.kind, [(r.side, r.sku, r.qty, r.total) for r in p.rows])
        for p in found.proposals
    ]


def keys(found: Interpretation) -> dict[tuple[str, int], Proposal]:
    """The entries by kind and time."""
    return {(p.kind, p.ts - T0): p for p in found.proposals}


# --- a whole evening ----------------------------------------------------------------------


def test_the_entries_of_all_characters_stand_in_the_order_of_time() -> None:
    assert said(interpret(evening().source())) == [
        (22, "A", "purchase", [("buy", CLOTH, 20, 18_000)]),
        (62, "B", "purchase", [("buy", LEATHER, 10, 900)]),
        (91, "A", "purchase", [("buy", BAG, 1, 12_000)]),
        (169, "A", "sale", [("sell", SCALE, 3, 1_500)]),
        (172, "A", "lost", [("deposit_lost", SCALE, 7, 63)]),  # 90 less 3 of 10
        (200, "A", "sale", [("sell", SWORD, 1, 9_000)]),
        (503, "A", "craft", [("craft_in", CLOTH, 7, 0), ("craft_out", BAG, 2, 0)]),
        (580, "B", "sale", [("sell", LEATHER, 4, 500)]),
        (590, "B", "sale", [("sell", None, 1, 700)]),
        (700, "A", "merchant", [("vendor_sell", SWORD, 1, 5_000)]),
    ]


def test_every_reason_for_which_something_is_only_listed() -> None:
    notes = Counter((n.kind, n.reason) for n in interpret(evening().source()).notes)
    assert notes == {
        ("purchase", "no_answer"): 1,
        ("purchase", "no_quote"): 1,
        ("purchase", "item"): 1,
        ("purchase", "not_loaded"): 1,
        ("lost", "deposit"): 1,
        ("sale", "unpaid"): 1,
        ("craft", "no_product"): 1,
        ("craft", "no_reagents"): 1,
        ("craft", "hidden"): 1,
        ("craft", "other_product"): 1,
        ("craft", "item"): 1,
        ("merchant", "no_price"): 1,
    }
    assert {reason for _, reason in notes} == set(get_args(Reason))


def test_what_else_the_records_tell() -> None:
    found = interpret(evening().source())
    ids = {guid[-1]: [a.id for a in own] for guid, own in found.auctions.items()}
    assert ids == {"A": [501, 502, 503, 504], "B": []}  # a posting is no entry, but it is known
    assert [(u.guid, u.sku, u.units) for u in found.unseen] == [(ALDA, BAG, 1), (BERT, LEATHER, 10)]
    assert [(b.ts - T0, b.units, b.total) for b in found.bought] == [(240, 5, 50), (640, 20, 200)]
    assert [(s.ts - T0, s.sku, s.net(())) for s in found.sold.values()] == [(700, SWORD, 1)]


def test_a_posting_is_no_entry() -> None:
    play = Play()
    play.open(0)
    play.post(10, 20, 2_000, ids=[7], dep=900)
    play.post(20, 3, 100_000, BAG, ids=[8, 9, 10], dep=3_000)
    play.own(30, 7, 20, 2_000, 80_000)
    play.close(40)
    found = interpret(World(play).source())
    assert (found.proposals, found.notes, found.closed) == ([], [], [])
    assert [(a.id, a.left) for a in found.auctions[ALDA]] == [(7, 20), (8, 1), (9, 1), (10, 1)]


def test_only_characters_that_count() -> None:
    world = evening()
    world.characters[ALDA] = replace(world.characters[ALDA], include=False)
    found = interpret(world.source())
    assert {p.guid for p in found.proposals} == set(found.auctions) == {BERT}


def test_nothing_is_remembered_and_the_order_of_the_uploads_does_not_matter() -> None:
    source = evening().source()
    found = interpret(source)
    assert interpret(source) == found
    other = World(trades=source.trades.values())
    other.add(bert())
    other.add(alda())
    assert interpret(other.source()) == found
    turned = {guid: source.records[guid] for guid in reversed(list(source.records))}
    assert interpret(replace(source, records=turned)) == found


def without(*skus: int) -> Catalogue:
    known = {goods: sku for goods, sku in CATALOGUE.skus.items() if sku not in skus}
    return replace(CATALOGUE, skus=known)


def test_what_the_tool_did_not_know_waits_until_it_does() -> None:
    play = Play()
    play.recipe(0, BAGS, BAG, 1, [(LEATHER, 2)])
    play.open(10)
    play.buy(20, 10, 900, LEATHER)
    play.cast(100, BAGS, 1)
    world = World(play)
    world.catalogue = without(LEATHER)
    before = interpret(world.source())
    assert before.proposals == []
    assert [(n.kind, n.reason) for n in before.notes] == [("purchase", "item"), ("craft", "item")]
    world.catalogue = CATALOGUE
    after = interpret(world.source())
    assert [(p.key, p.ticked) for p in after.proposals] == [(n.key, True) for n in before.notes]
    assert after.notes == []


# --- since when ---------------------------------------------------------------------------


@pytest.mark.parametrize("since", [0, 22, 23, 91, 92, 172, 173, 503, 504, 640, 641, 700, 701])
def test_nothing_is_proposed_for_a_time_before_the_records_are_complete(since: int) -> None:
    world = evening()
    left = next(p for p in interpret(world.source()).proposals if p.ts == T0 + 91)
    world.decisions[left.key.split(":")[1]] = "left"
    every, some = interpret(world.source(since=0)), interpret(world.source(since=T0 + since))
    for name in ("proposals", "notes", "bought"):
        later = [x for x in getattr(every, name) if x.ts >= T0 + since]
        assert [x.ts for x in getattr(some, name)] == [x.ts for x in later], name
    assert len(some.closed) == (since <= 91)
    # What happened before still counts: goods bought, posted and sold.
    assert [a.id for a in some.auctions[ALDA]] == [501, 502, 503, 504]
    assert (some.unseen, some.sold) == (every.unseen, every.sold)


def test_a_letter_finds_its_purchase_from_before_that_time() -> None:
    play = Play()
    play.open(0)
    play.buy(8, 20, 18_000)
    play.close(20)
    play.won(HOUR, 60, 20, 18_000)
    assert interpret(World(play).source(since=T0 + 30)).proposals == []


# --- what is decided ----------------------------------------------------------------------


def book(world: World, p: Proposal) -> list[int]:
    """Writes an entry into the ledger, without anything it may lack."""
    out = []
    for row in p.rows:
        world.trades[world.next_id] = row.trade(world.next_id)
        world.links += [
            Link(world.next_id, r, None, None, 1, datetime.fromtimestamp(NOW, UTC), None)
            for r in p.records
        ]
        out.append(world.next_id)
        world.next_id += 1
    world.decisions |= dict.fromkeys(p.records, "booked")
    return out


def test_a_trade_that_was_booked_then_edited_then_deleted_is_not_proposed_again() -> None:
    world = evening()
    found = interpret(world.source())
    purchase = found.proposals[0]
    (number,) = book(world, purchase)

    def again() -> Interpretation:
        """The user uploads the file once more."""
        assert world.add(alda(), bert()) == 0
        return interpret(world.source())

    others = [p.key for p in found.proposals[1:]]
    assert ([p.key for p in again().proposals], again().closed) == (others, [])
    world.trades[number] = replace(world.trades[number], qty=15, total=1, source="form")
    assert ([p.key for p in again().proposals], again().closed) == (others, [])
    del world.trades[number]
    world.links = []
    assert [p.key for p in again().proposals] == others
    assert [(c.proposal.key, c.state) for c in again().closed] == [(purchase.key, "deleted")]


def test_a_second_look_at_something_decided_shares_the_decision() -> None:
    """A letter that a second computer saw too, and the letter of a purchase booked before."""
    first, second = Play(), Play(HOUR, db="CCCC0003")
    first.open(0)
    ok = first.buy(8, 20, 18_000)
    first.close(20)
    seen = first.sold(100, 90, 4, 500, item=LEATHER)
    world = World(first)
    for p in interpret(world.source()).proposals:
        book(world, p)
    again = second.sold(HOUR, 90, 4, 500, item=LEATHER)
    letter = second.won(HOUR, 10, 20, 18_000)
    world.add(second)
    found = interpret(world.source())
    assert (found.proposals, found.shares) == ([], {again: seen, letter: ok})


# --- what waits for what (3.8) ------------------------------------------------------------


def shopping(p: Play, t: int, *purchases: tuple[int, int], known: bool = True) -> list[str]:
    """Purchases (item, units) of one visit, and their keys. `known`: whether the house is."""
    if known:
        p.open(t)
    else:
        p.open(t, npc=1, maps=None)
    out = [p.buy(t + 10 * i, units, 100 * units, item) for i, (item, units) in enumerate(purchases)]
    p.close(t + 10 * len(purchases))
    return [f"purchase:{record}" for record in out]


def test_a_sale_waits_for_the_open_purchases_of_its_item_before_it() -> None:
    play = Play()
    play.sold(5_000, 90, 1, 100, item=BOLT)  # before the visit
    asked = shopping(play, 100, (CLOTH, 10), (BOLT, 5), (CLOTH, 20), known=False)
    shopping(play, 200, (CLOTH, 30))
    play.sold(5_000, 300, 5, 1_000)
    later = shopping(play, 400, (CLOTH, 40), known=False)
    play.sold(5_000, 402, 6, 1_200)  # in the same second as the last purchase
    found = keys(interpret(World(play).source()))
    after = {p.ts - T0: p.after for p in found.values() if p.kind == "sale"}
    assert after == {90: [], 300: [asked[0], asked[2]], 402: [asked[0], asked[2], *later]}
    assert [found["sale", t].ticked for t in after] == [True, False, False]
    assert all(p.after == [] for p in found.values() if p.kind == "purchase")


def test_a_craft_waits_and_what_it_makes_waits_for_it() -> None:
    play = Play()
    play.recipe(0, BAGS, BAG, 1, [(CLOTH, 4), (THREAD, 1)])
    asked = shopping(play, 100, (CLOTH, 10), known=False)
    craft = "craft:" + play.cast(200, BAGS, 1)
    play.sold(900, 300, 1, 9_000, item=BAG)
    play.back(900, 310, 1, BAG)
    play.shop(1_000, (BAG, -1, 50, 0, 0), after=play.n)
    found = {p.kind: p for p in interpret(World(play).source()).proposals}
    assert (found["craft"].after, found["craft"].ticked) == (asked, False)
    assert (found["sale"].after, found["sale"].ticked) == ([craft], False)
    assert (found["merchant"].after, found["merchant"].ticked) == ([craft], False)


def test_what_happened_in_one_second_stands_in_the_order_of_its_records() -> None:
    play = Play()
    play.recipe(0, BAGS, BAG, 1, [(CLOTH, 4)])
    asked = shopping(play, 100, (CLOTH, 10), known=False)
    play.cast(102, BAGS, 1)  # in the second of the purchase
    purchase, craft = interpret(World(play).source()).proposals
    assert (purchase.ts, craft.after) == (craft.ts, asked)


def test_a_sale_waits_for_a_craft_of_which_the_tool_does_not_know_an_item() -> None:
    play = Play()
    play.recipe(0, BAGS, BAG, 1, [(LEATHER, 2)])
    play.recipe(0, OTHERS, LEATHER, 1, [(CLOTH, 2)])
    play.recipe(0, EMPTY, BAG, 1, [])
    play.cast(50, EMPTY, 1)  # nothing can come of this one
    craft = "craft:" + play.cast(100, BAGS, 1)
    play.cast(110, OTHERS, 1, LEATHER)  # makes what nobody can name yet
    play.sold(900, 99, 1, 8_000, item=BAG)
    play.sold(900, 100, 1, 9_000, item=BAG)  # in the same second
    play.sold(900, 120, 1, 700, name="Thing of nobody")
    world = World(play)
    world.catalogue = without(LEATHER)
    early, sale, thing = interpret(world.source()).proposals
    assert (early.after, sale.after, thing.after) == ([], [craft], [])
    assert (early.ticked, sale.ticked) == (True, False)
    world.catalogue = CATALOGUE
    assert keys(interpret(world.source()))["sale", 100].ticked


@pytest.mark.parametrize(("units", "waits"), [(12, True), (10, False)])
def test_a_purchase_that_may_be_a_trade_logged_by_hand_is_open_when_units_do_not_fit(
    units: int, waits: bool
) -> None:
    play = Play()
    (key,) = shopping(play, 100, (CLOTH, 10))
    play.sold(900, 800, 5, 1_000)
    by_hand = trade(1, 110, "buy", units, 1_000)
    purchase, sale = interpret(World(play, trades=[by_hand]).source()).proposals
    assert purchase.hand is not None
    assert purchase.ticked is not waits
    assert (sale.after, sale.ticked) == ([key] if waits else [], not waits)


def test_a_sale_that_is_a_trade_logged_by_hand_waits_for_nothing() -> None:
    play = Play()
    asked = shopping(play, 100, (CLOTH, 10), known=False)
    play.sold(900, 800, 5, 1_000)
    world = World(play, trades=[trade(1, 900, "sell", 5, 1_000)])
    _, sale = interpret(world.source()).proposals
    assert (sale.after, sale.ticked) == (asked, True)  # with "Another trade" it does


def test_the_oldest_twenty_are_named() -> None:
    play = Play()
    play.recipe(0, BAGS, BAG, 1, [(CLOTH, 4), (LEATHER, 1)])
    goods = [(LEATHER if i % 3 == 1 else CLOTH, i + 1) for i in range(40)]
    asked = shopping(play, 100, *goods, known=False)
    play.cast(1_000, BAGS, 1)
    play.sold(2_000, 1_500, 5, 1_000)
    *_, craft, sale = interpret(World(play).source()).proposals
    assert craft.after == asked[:20]
    assert (
        sale.after
        == [key for key, (item, _) in zip(asked, goods, strict=True) if item == CLOTH][:20]
    )


def test_letters_joined_to_one_sale_stand_and_wait_at_the_time_of_the_last() -> None:
    play = Play()
    asked = shopping(play, 100, (CLOTH, 10), known=False)
    play.sold(900, 50, 4, 400)
    play.sold(900, 200, 6, 600)
    world = World(play, trades=[trade(1, 900, "sell", 10, 1_000)])
    purchase, sale = interpret(world.source()).proposals
    assert (purchase.kind, sale.ts - T0, len(sale.rows), sale.after) == ("purchase", 200, 2, asked)


def test_the_crafts_of_two_characters_follow_each_other_in_time() -> None:
    alda, bert = Play(), Play(guid=BERT, db="BBBB0002")
    for play in (alda, bert):
        play.recipe(0, BAGS, BAG, 1, [(CLOTH, 4)])
    alda.cast(100, BAGS, 4)
    alda.shop(150, (THREAD, 5, 2, 10, 1))
    alda.cast(300, BAGS, 3)
    bert.cast(200, BAGS, 5)
    world = World(alda, bert, trades=[trade(1, 400, "craft_out", 7, 0, sku=BAG)])
    found = interpret(world.source()).proposals
    # 4, 5 and 3: no neighbours are the seven that were logged, so all of them ask.
    assert [(p.crafts, p.hand) for p in found] == [(1, Hand((1,), None))] * 3


def test_thousands_that_wait_take_no_time() -> None:
    play, other = Play(), Play(90_000, db="CCCC0003")
    shopping(play, 0, *[(CLOTH, i + 1) for i in range(4_000)], known=False)
    for i in range(4_000):
        other.sold(90_000, 50_000 + i, 1, 1_000 + i)
    source = World(play, other).source()
    begin = time.perf_counter()
    found = interpret(source)
    assert time.perf_counter() - begin < 8
    assert all(len(p.after) == 20 for p in found.proposals if p.kind == "sale")


# --- fields that are missing --------------------------------------------------------------

Data = Mapping[str, Any]


def changed(source: Source, change: Callable[[Stored], Data]) -> Source:
    records = {
        guid: [replace(r, data=change(r)) for r in mine] for guid, mine in source.records.items()
    }
    return replace(source, records=records)


def sound(found: Interpretation) -> None:
    """Whatever is missing, what is proposed can be booked."""
    entries = [r for p in found.proposals for r in p.records]
    assert len(entries) == len(set(entries))
    assert len({p.key for p in found.proposals}) == len(found.proposals)
    for p in found.proposals:
        assert p.records
        assert p.key == f"{p.kind}:{p.records[0]}"
        assert (p.kind == "correction") == (not p.rows)
        for row in p.rows:
            assert row.qty > 0
            assert 0 <= row.cut <= row.total or row.side in ("craft_in", "craft_out")
            asked = {q.what for q in p.questions}
            assert (row.sku is None) == ("sku" in asked)
            assert (row.house is None) == ("house" in asked or p.kind == "merchant")


OPTIONAL = [
    (kind, name)
    for kind, fields in KINDS.items()
    for name in fields
    if name not in NEEDED.get(kind, ())
]


@pytest.mark.parametrize(("kind", "name"), OPTIONAL, ids=str)
def test_a_field_that_is_missing_in_every_record(kind: str, name: str) -> None:
    def change(r: Stored) -> Data:
        return {k: v for k, v in r.data.items() if r.kind != kind or k != name}

    sound(interpret(changed(evening().source(), change)))


def test_the_evening_has_every_field() -> None:
    sound(interpret(evening().source()))
    known = {(kind, name) for kind, names in KINDS.items() for name in names}
    records = [r for mine in evening().source().records.values() for r in mine]
    # A visit to a merchant is stored line by line.
    assert known - {(r.kind, name) for r in records for name in r.data} == {("shop", "rows")}
    assert {r.kind for r in records} == set(KINDS)


@pytest.mark.parametrize("seed", range(20))
def test_a_tenth_of_all_fields_is_missing(seed: int) -> None:
    rng = random.Random(seed)

    def change(r: Stored) -> Data:
        needed = {*NEEDED.get(r.kind, ()), "row"}
        return {k: v for k, v in r.data.items() if k in needed or rng.random() > 0.1}

    sound(interpret(changed(evening().source(), change)))


ENTRIES = [("att", 4), ("need", 2), ("back", 2), ("row", 6)]


@pytest.mark.parametrize(("name", "place"), [(x, i) for x, n in ENTRIES for i in range(n)])
def test_an_entry_of_a_row_that_the_game_did_not_give(name: str, place: int) -> None:
    def gap(row: list[Any]) -> list[Any]:
        return [None if i == place else value for i, value in enumerate(row)]

    def change(r: Stored) -> Data:
        if name not in r.data:
            return r.data
        rows = r.data[name]
        return {**r.data, name: gap(rows) if name == "row" else [gap(row) for row in rows]}

    sound(interpret(changed(evening().source(), change)))


@pytest.mark.parametrize("name", [*sorted(HEADER.keys() - {"guid"}), "the whole header"])
def test_a_header_that_lacks_something(name: str) -> None:
    source = evening().source()
    headers = {(p.db, p.number): p.header for p in (alda(), bert())}
    sessions = {
        (db, number): Session.of(db, number, {k: v for k, v in header.items() if k != name})
        for (db, number), header in headers.items()
        if name != "the whole header"
    }
    sound(interpret(replace(source, sessions=sessions)))


def test_a_character_without_records() -> None:
    assert interpret(World(Play()).source()) == Interpretation()
