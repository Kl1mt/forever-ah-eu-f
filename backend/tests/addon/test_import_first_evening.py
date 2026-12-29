"""What the first file from the running game showed and nobody had known before (P18 C2,
`FACTS.md` 4b), played once more: the records are those of the game field by field; players, goods,
times and amounts are invented. The ledger is worked out by hand.

One character of the Alliance, four hours. Before the addon came they had bought 100 Scales, which
came in two letters of one second. They post one Cloth for 5 gold by mistake, cancel it and post it
again for 5 silver, post eleven stacks of 5 Stew and one Bag, put a poison on their sword, and look
into the mailbox twice."""

from __future__ import annotations

from fah.addon.booking import book, defaults, review
from fah.addon.interpret import interpret
from fah.addon.model import DAY
from tests.addon.records import (
    ALDA,
    BAG,
    CLOTH,
    HOUR,
    LEATHER,
    SCALE,
    STEW,
    SWORD,
    T0,
    Play,
    World,
    link,
)

HOUSE = {"from": "Alliance Auction House"}
ALLIANCE = 111
MISTAKE, AGAIN, SINGLE, OLD = 50, 51, 52, 40
STACKS = range(60, 71)
MAIL, LATER = 600, 4 * HOUR


def answered(play: Play, t: int, what: int, auction: int) -> str:
    """The game tells of an auction: the notice comes just before the event [A8]."""
    notice = play.add(t, "notice", what=what, id=auction)
    play.add(t, "gone", id=auction)
    return notice


def evening() -> tuple[Play, dict[str, list[str]]]:
    play, told = Play(), dict[str, list[str]]()
    play.open(0)
    play.post(10, 1, 50_000, CLOTH, [MISTAKE], dur=1, dep=3, named=False)
    play.own(20, MISTAKE, 1, 50_000, 2 * HOUR - 10, CLOTH)
    play.add(30, "cancel", id=MISTAKE, cost=0)
    answered(play, 31, 1, ALLIANCE)  # the number of the house in place of the auction's [A7]
    play.post(40, 1, 500, CLOTH, [AGAIN], dur=1, dep=3, named=False)
    play.post(50, 1, 20_000, BAG, [SINGLE], dur=1, dep=60, named=False)
    for n, auction in enumerate(STACKS):
        play.post(60 + 2 * n, 5, 9_975, STEW, [auction], dur=1, dep=375, named=False)
    play.close(100)

    # A purchase with more stacks than fit into one letter: equal letters of one second [A14].
    for _ in range(2):
        play.won(MAIL, -4 * DAY, 50, 25_025, SCALE, buyout=50, dep=0, **HOUSE)
    play.back(MAIL, 31, 1, CLOTH, "cancelled", **HOUSE)

    # A poison: a result without a cast [A18].
    play.add(700, "made", item=SWORD, link=link(SWORD), qty=1, op=7, ench=1)

    # Sales and an expiry are told far from the auction house too [A8].
    told["Cloth"] = [answered(play, 1_000, 4, AGAIN)]
    told["Bag"] = [answered(play, 2_000, 4, SINGLE)]
    told["Stew"] = [answered(play, 3_000 + n, 4, auction) for n, auction in enumerate(STACKS)]
    answered(play, 5_000, 5, OLD)  # posted before the addon came: its deposit is not known

    # The goods that stack get their letters when the mailbox is opened, one for all of a price;
    # the letter of the bag has the time of its sale [A13].
    play.sold(LATER, LATER, 1, 500, 25, CLOTH, buyout=1, dep=3, gold=478, **HOUSE)
    play.sold(LATER, LATER, 55, 548_625, 27_431, STEW, buyout=55, dep=4_125, gold=525_319, **HOUSE)
    play.sold(LATER, 2_000, 1, 20_000, 1_000, BAG, buyout=20_000, dep=60, gold=19_060, **HOUSE)
    play.back(LATER, 5_000, 4, LEATHER, "expired", **HOUSE)
    return play, told


def test_the_first_evening() -> None:
    play, told = evening()
    world = World()
    world.add(play)
    found = interpret(world.source())
    assert [(p.kind, q.what) for p in found.proposals for q in p.questions] == []
    assert [(n.kind, n.reason, n.name) for n in found.notes if n.kind == "lost"] == [
        ("lost", "deposit", "Leather")
    ]
    # Both postings of the cloth have their own end, and the one that was put right has sold.
    ends = {a.id: (a.left, a.returned) for a in found.auctions[ALDA]}
    assert ends[MISTAKE] == (0, T0 + 31)
    assert ends[AGAIN] == (0, None)
    # Every sale is linked with what the game told of it, so that its time is known.
    sales = {p.rows[0].sku: sorted(p.evidence) for p in found.proposals if p.kind == "sale"}
    assert sales == {CLOTH: told["Cloth"], BAG: told["Bag"], STEW: sorted(told["Stew"])}

    world.apply(book(review(world.source(), found), defaults(found)))
    assert world.rows("buy", "sell", "deposit_lost", "craft_out") == [
        ("buy", ALLIANCE, SCALE, 50, 25_025, 0),
        ("buy", ALLIANCE, SCALE, 50, 25_025, 0),
        ("deposit_lost", ALLIANCE, CLOTH, 1, 3, 0),
        ("sell", ALLIANCE, BAG, 1, 20_000, 1_000),
        ("sell", ALLIANCE, CLOTH, 1, 500, 25),
        ("sell", ALLIANCE, STEW, 55, 548_625, 27_431),
    ]
