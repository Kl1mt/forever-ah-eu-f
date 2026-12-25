"""P18: stock and gold against the game (spec 13 section 5)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from typing import Any

import pytest

from fah.addon import stock
from fah.addon.model import (
    DAY,
    LAG,
    Auction,
    Correction,
    Interpretation,
    Question,
    Row,
    StockAnswer,
    StockLine,
    Unseen,
)
from fah.ledger import core
from fah.ledger.core import Trade
from tests.addon.records import (
    AGILITY,
    ALDA,
    BAG,
    BERT,
    CLOTH,
    LEATHER,
    ORK,
    T0,
    TUNIC,
    Play,
    World,
    entry,
    link,
    trade,
)

GOLD, SILVER = 10_000, 100
GREY = 7_777  # an item that the tool does not know


def looked(t: int, guid: str = ALDA, db: str = "AAAA0001", **goods: Any) -> Play:
    """A character who was looked at. `Play.look` says what can be named."""
    play = Play(guid=guid, db=db)
    play.close(t)
    play.look(t, **goods)
    return play


def auction(units: int | None, left: int, *, end: int = DAY, **fields: Any) -> Auction:
    """An own auction of cloth of which no letter has settled `left` units."""
    given: dict[str, Any] = {"sku": CLOTH, "item": CLOTH, "deposit": None} | fields
    return Auction(
        id=1, visit=None, house=111, link=None, name="Cloth", units=units, unit=100, bid=None,
        posted=T0, end=T0 + end, recorded=True, left=left, **given,
    )  # fmt: skip


def lines(
    world: World, found: Interpretation | None = None, hidden: Iterable[str] = ()
) -> dict[int, tuple[int, int, bool]]:
    """(units of the ledger, units of the game, whether an entry is open) of each item."""
    table = stock.compare(world.source(), found or Interpretation(), set(hidden))
    assert [line.sku for line in table] == sorted({line.sku for line in table})
    return {line.sku: (line.ledger, line.game, line.open) for line in table}


# --- units ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ledger", "goods", "found", "game"),
    [
        (
            {111: 30, 117: 10},
            {"bags": [(CLOTH, 12)], "bank": [(CLOTH, 5)], "mail": [(CLOTH, 10)]},
            Interpretation(),
            27,
        ),
        ({111: 20}, {"bags": []}, Interpretation(auctions={ALDA: [auction(20, 20)]}), 20),
        ({111: 10}, {"bags": []}, Interpretation(unseen=[Unseen(ALDA, CLOTH, 10, T0)]), 10),
        ({111: 20}, {"bags": []}, Interpretation(auctions={ALDA: [auction(20, 20)]}), 20),
        ({111: 40}, {"bags": [], "mail": []}, Interpretation(), 0),
    ],
    ids=[
        "13 too many: 12 in the bags, 5 in the bank and 10 in letters",
        "20 in the bags, all posted, logout",
        "bought live, letter not seen",
        "12 running and 8 sold, whose money has not come",
        "40 too many: mailed to an own character who has not opened the mailbox",
    ],
)
def test_the_ledger_and_the_game(
    ledger: dict[int, int], goods: dict[str, Any], found: Interpretation, game: int
) -> None:
    trades = [trade(i, 0, "buy", n, n, house=h) for i, (h, n) in enumerate(ledger.items(), 1)]
    world = World(looked(600, **goods), trades=trades)
    assert lines(world, found) == {CLOTH: (sum(ledger.values()), game, False)}


@pytest.mark.parametrize(("mail", "counts"), [(None, True), (3 * DAY, True), (3 * DAY + 1, False)])
def test_a_day_after_the_end_or_the_purchase_no_letter_comes_any_more(
    mail: int | None, counts: bool
) -> None:
    """Counted from the look at the mailbox, whatever else was looked at since."""
    play = looked(9 * DAY, bags=[(BAG, 1)])
    if mail is not None:
        play.look(mail, mail=[])
    found = Interpretation(
        auctions={ALDA: [auction(20, 12, end=2 * DAY)]},
        unseen=[Unseen(ALDA, LEATHER, 5, T0 + 2 * DAY)],
    )
    out = {CLOTH: (0, 12, False), LEATHER: (0, 5, False)} if counts else {}
    assert lines(World(play), found) == {**out, BAG: (0, 1, False)}


def test_all_houses_and_all_included_characters_together() -> None:
    plays = [
        looked(600, bags=[(CLOTH, 1), (CLOTH, 2)]),
        looked(600, ORK, "AAAA0002", bags=[(CLOTH, 4)]),
        looked(600, BERT, "AAAA0003", bags=[(CLOTH, 8)]),
    ]
    trades = [trade(i, 0, "buy", 2, 2, house=house) for i, house in enumerate((111, 114, 117), 1)]
    world = World(*plays, trades=trades)
    world.characters[BERT] = replace(world.characters[BERT], include=False)
    found = Interpretation(auctions={guid: [auction(16, 16)] for guid in (ALDA, ORK)})
    assert lines(world, found) == {CLOTH: (6, 1 + 2 + 4 + 2 * 16, False)}


def test_goods_that_the_tool_does_not_know_are_left_out() -> None:
    play = looked(600, bags=[(GREY, 5)])
    play.state["bags"]["rows"] += [
        [TUNIC, link(TUNIC, AGILITY), 1],
        [CLOTH, None, 3],
        [BAG, None, None],
    ]
    found = Interpretation(auctions={ALDA: [auction(5, 5, sku=None)]})
    assert lines(World(play), found) == {CLOTH: (0, 3, False), 101: (0, 1, False)}


def test_what_neither_side_holds_has_no_line() -> None:
    world = World(
        looked(600, bags=[(LEATHER, 0)]),
        trades=[trade(1, 0, "buy", 5, 50), trade(2, 9, "sell", 5, 90)],
    )
    assert lines(world, Interpretation(auctions={ALDA: [auction(20, 0)]})) == {}


def test_an_item_of_an_open_entry_offers_no_difference() -> None:
    skus = (CLOTH, LEATHER, BAG, 4, 5, 90, 117)  # the last one has the number of a house
    trades = [trade(i, 0, "buy", 5, 50, sku=sku) for i, sku in enumerate(skus, 1)]
    choice = Question("sku:x", "sku", (LEATHER, BAG), ALDA, T0, "Bag")
    house = Question("house:x", "house", (111, 117), ALDA, T0, None)
    unknown = Row(T0, None, None, "sell", 1, 90)
    proposals = [
        entry("sale", 1, Row(T0, 111, CLOTH, "sell", 1, 90), Row(T0, 111, 77, "sell", 1, 90)),
        entry("sale", 2, unknown, questions=[choice, house]),
        entry("correction", 3, changes=[Correction(4, 1, 10)]),
        entry("merchant", 4, Row(T0, None, 5, "vendor_sell", 1, 90)),
    ]
    world = World(looked(600, bags=[]), trades=trades)
    table = lines(world, Interpretation(proposals=proposals), [proposals[3].key])
    assert {sku for sku, (*_, open_) in table.items() if open_} == {CLOTH, LEATHER, BAG, 4}
    assert table.keys() == set(skus)


def test_nothing_is_compared_before_anybody_has_looked() -> None:
    trades = [trade(1, 0, "buy", 5, 50)]
    assert lines(World(trades=trades)) == {}  # a user without the addon
    never = Play()
    never.close(0)
    for play in (never, looked(600, gold=5)):
        world = World(play, trades=trades)
        assert lines(world, Interpretation(auctions={ALDA: [auction(5, 5)]})) == {}
    empty: list[dict[str, Any]] = [{"bags": []}, {"bank": []}, {"mail": []}]
    for goods in empty:
        assert lines(World(looked(600, **goods), trades=trades)) == {CLOTH: (5, 0, False)}


@pytest.mark.parametrize(
    ("late", "included", "fits"), [(LAG, True, True), (LAG + 1, True, False), (DAY, False, True)]
)
def test_nothing_is_compared_while_records_are_still_to_come(
    late: int, included: bool, fits: bool
) -> None:
    """A character was looked at more than ten minutes after its newest record that is here."""
    behind = Play(guid=BERT, db="AAAA0002")
    behind.close(600)
    behind.look(600 + late, bags=[(CLOTH, 1)], gold=5)
    world = World(looked(600, bags=[(CLOTH, 1)], gold=5), behind)
    world.characters[BERT] = replace(world.characters[BERT], include=included)
    source = world.source()
    assert bool(stock.compare(source, Interpretation(), ())) == fits
    assert (stock.purse(source, Interpretation()) is not None) == fits


def test_the_home_house_and_the_look_of_the_character_who_holds_most() -> None:
    plays = [
        looked(600, bags=[(CLOTH, 1), (LEATHER, 3)]),
        looked(900, ORK, "AAAA0002", bank=[(CLOTH, 2)]),
    ]
    plays[1].look(700, bags=[])
    world = World(*plays, trades=[trade(1, 0, "buy", 5, 50, sku=BAG)], home_house=114)
    table = {x.sku: x for x in stock.compare(world.source(), Interpretation(), ())}
    assert table == {
        CLOTH: StockLine(CLOTH, 0, 3, False, 114, T0 + 900),
        LEATHER: StockLine(LEATHER, 0, 3, False, 111, T0 + 600),
        BAG: StockLine(BAG, 5, 0, False, 114, T0 + 900),  # nobody: the user's own house
    }


def test_a_character_who_never_looked_can_hold_most_of_them() -> None:
    """He has posted them. The time is then that of the newest look there is."""
    never = Play(guid=ORK, db="AAAA0002")
    never.close(0)
    world = World(looked(600, bags=[]), never)
    found = Interpretation(auctions={ORK: [auction(20, 20)]})
    assert stock.compare(world.source(), found, ()) == [
        StockLine(CLOTH, 0, 20, False, 114, T0 + 600)
    ]


# --- gold ----------------------------------------------------------------------------------


def purse(world: World, **found: Any) -> tuple[int, int] | None:
    out = stock.purse(world.source(), Interpretation(**found))
    if out is None:
        return None
    assert out.copper == sum(x.gold + x.letters + x.deposits for x in out.lines)
    return out.copper, out.ts - T0


def test_120_gold_and_35_with_8_in_letters_and_30_silver_in_deposits() -> None:
    world = World(
        looked(600, gold=120 * GOLD, mail=[], purse=5 * GOLD),
        looked(700, BERT, "AAAA0002", gold=35 * GOLD, mail=[], purse=3 * GOLD),
    )
    out = {ALDA: [auction(20, 20, deposit=30 * SILVER)]}
    assert purse(world, auctions=out) == (163 * GOLD + 30 * SILVER, 700)


@pytest.mark.parametrize(
    ("own", "copper"),
    [
        (auction(20, 12, deposit=900), 540),
        (auction(2, 1, deposit=5), 5 - 3),
        (auction(20, 20, deposit=900), 900),
        (auction(20, 0, deposit=900), 0),
        (auction(20, 20), 0),
        (auction(None, 20, deposit=900), 0),
        (auction(20, 20, deposit=900, end=0), 0),
    ],
    ids=[
        "8 of 20 sold: 540 of 900 are still out",
        "the share of what was sold is rounded half up",
        "no letter yet",
        "all settled",
        "not known",
        "not known of how many units",
        "ended, and more than a day later no letter had come",
    ],
)
def test_the_deposit_that_is_still_out(own: Auction, copper: int) -> None:
    assert purse(World(looked(DAY + 1, gold=5, mail=[])), auctions={ALDA: [own]}) == (
        5 + copper,
        DAY + 1,
    )


def test_the_gold_has_the_time_of_the_newest_look_at_gold_or_mailbox() -> None:
    mailbox = looked(700, BERT, "AAAA0002", mail=[], purse=3)
    bags = looked(900, ORK, "AAAA0003", bags=[])
    world = World(looked(600, gold=5), mailbox, bags)
    assert purse(world) == (5 + 3, 700)
    out = stock.purse(world.source(), Interpretation())
    assert out is not None
    assert [(x.guid, x.seen, x.gold, x.letters) for x in out.lines] == [
        (ALDA, T0 + 600, 5, 0),
        (BERT, T0 + 700, 0, 3),
        (ORK, 0, 0, 0),  # never looked at, and the page says so
    ]


def test_no_gold_before_anybody_has_looked_at_it() -> None:
    assert purse(World()) is None
    assert purse(World(looked(600, mail=[], purse=5))) is None
    world = World(looked(600, gold=5), looked(600, BERT, "AAAA0002", gold=7))
    world.characters[BERT] = replace(world.characters[BERT], include=False)
    assert purse(world) == (5, 600)
    world.characters[ALDA] = replace(world.characters[ALDA], include=False)
    assert purse(world) is None


# --- what an answer writes -----------------------------------------------------------------


def settled(
    said: StockAnswer, game: int, *trades: Trade, seen: int = 600, last: int = 0
) -> list[tuple[int, int | None, int, int]]:
    """(seconds after T0, house, units, total)"""
    source = World(trades=trades).source()
    line = StockLine(CLOTH, 0, game, False, 114, T0 + seen)
    rows = stock.settle(source, line, said, core.replay(trades), T0 + last)
    assert all((r.sku, r.side, r.source) == (CLOTH, "adjust", "form") for r in rows)
    return [(r.ts - T0, r.house, r.qty, r.total) for r in rows]


def test_units_used_by_the_user_go_at_the_cost_of_the_oldest() -> None:
    lots = [
        trade(1, 0, "buy", 3, 100),
        trade(2, 5, "buy", 7, 900),
        trade(3, 6, "buy", 9, 90, sku=BAG),
    ]
    assert settled(StockAnswer("used"), 5, *lots) == [(600, 111, -5, 100 + 257)]
    assert settled(StockAnswer("lost"), 5, *lots) == [(600, 111, -5, 0)]


def test_a_house_that_holds_nothing_gives_nothing() -> None:
    held = trade(1, 0, "buy", 5, 50, house=117)
    assert settled(StockAnswer("lost"), 3, held) == [(600, 117, -2, 0)]


@pytest.mark.parametrize("game", [5, 6])
def test_units_that_are_no_longer_too_many_stay(game: int) -> None:
    for do in ("used", "lost"):
        assert settled(StockAnswer(do), game, trade(1, 0, "buy", 5, 50)) == []


@pytest.mark.parametrize(("game", "rows"), [(4, []), (5, []), (6, [(600, 114, 1, 7)])])
def test_units_that_are_no_longer_missing_are_not_added(game: int, rows: list[Any]) -> None:
    assert settled(StockAnswer("add", 7), game, trade(1, 0, "buy", 5, 50)) == rows


def test_the_rows_of_an_answer_come_after_the_last_trade() -> None:
    held = trade(1, 0, "buy", 5, 50)
    assert settled(StockAnswer("lost"), 0, held, last=599) == [(600, 111, -5, 0)]
    assert settled(StockAnswer("lost"), 0, held, last=700) == [(700, 111, -5, 0)]
    assert settled(StockAnswer("add"), 9, held, last=700) == [(700, 114, 4, 0)]
