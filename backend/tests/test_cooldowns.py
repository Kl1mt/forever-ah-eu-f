"""Who waits for a cooldown, from the crafts a user logged (spec 08 section 4)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from fah.strategy import cooldowns as cd

T0 = datetime(2026, 12, 26, 12, tzinfo=UTC)
THORIUM, CRYSTAL, BAR, EARTH, UNDEATH, WATER, IRON, GOLD, GOLD_ORE = range(1, 10)
ARCANITE = cd.Recipe(9840, "Arcanite", BAR, 169_200, "transmute", {THORIUM: 1, CRYSTAL: 1})
TO_WATER = cd.Recipe(9944, "Earth to Water", WATER, 82_800, "transmute", {EARTH: 1})
UN_WATER = cd.Recipe(9947, "Undeath to Water", WATER, 82_800, "transmute", {UNDEATH: 1})
TO_GOLD = cd.Recipe(6020, "Iron to Gold", GOLD, 3_600, None, {IRON: 2})
RECIPES = [TO_GOLD, ARCANITE, TO_WATER, UN_WATER]


def at(hours: float) -> datetime:
    return T0 + timedelta(hours=hours)


@pytest.mark.parametrize(
    ("product", "used", "found"),
    [
        (BAR, [THORIUM, CRYSTAL], ARCANITE),
        (BAR, [THORIUM], ARCANITE),  # the crystal came back: no row in the ledger
        (WATER, [UNDEATH], UN_WATER),
        (GOLD, [IRON], TO_GOLD),
        (GOLD, [GOLD_ORE], None),  # smelted
        (GOLD, [IRON, GOLD_ORE], None),
        (BAR, [], None),
        (None, [IRON], None),
    ],
)
def test_a_craft_is_known_by_product_and_reagents(
    product: int | None, used: list[int], found: cd.Recipe | None
) -> None:
    assert cd.recognise(RECIPES, product, used) is found


def test_the_crafts_follow_from_the_units() -> None:
    assert cd.crafts_of(TO_GOLD.reagents, {IRON: 6}) == 3
    assert cd.crafts_of(TO_GOLD.reagents, {IRON: 5}) == 3  # one iron came back
    assert cd.crafts_of(ARCANITE.reagents, {THORIUM: 1, CRYSTAL: 2}) == 2


def _ends(ledger: list[cd.Made], casts: list[cd.Made], now: float) -> list[datetime]:
    w = cd.waiting(ledger, casts, at(now)).get("transmute")
    return [] if w is None else list(w.ends)


def test_the_examples_of_the_spec() -> None:
    """Two alchemists (spec 08 section 4, the table)."""
    arcanite, water = cd.Made(ARCANITE, at(0)), cd.Made(TO_WATER, at(10))
    assert _ends([], [], 1) == []
    assert _ends([arcanite], [], 1) == [at(47)]
    assert _ends([arcanite, water], [], 11) == [at(33), at(47)]
    assert _ends([arcanite, water], [], 33) == [at(47)]  # over in the second it ends
    assert _ends([arcanite, water], [], 47) == []
    # the same Arcanite, seen by the addon and then booked: one waits, not two
    seen = cd.Made(ARCANITE, at(0), guid="A")
    assert _ends([arcanite], [seen], 1) == [at(47)]
    # the addon saw both, one of them is booked
    assert _ends([arcanite], [seen, cd.Made(TO_WATER, at(10), guid="B")], 11) == [at(33), at(47)]
    # one character holds one cooldown, whatever it made before
    again = [cd.Made(TO_WATER, at(-24), guid="A"), seen]
    assert _ends([], again, -23.5) == [at(47)]


def test_a_logged_craft_no_cast_explains_counts_beside_the_casts() -> None:
    """The addon saw the Arcanite of one, the other's Water was written down by hand."""
    seen = cd.Made(ARCANITE, at(0), guid="A")
    water = cd.Made(TO_WATER, at(10))
    assert _ends([water], [seen], 11) == [at(33), at(47)]
    assert _ends([water], [seen], 33) == [at(47)]
    # one cast explains one craft: both alchemists made Arcanite, one of them without the addon
    assert _ends([cd.Made(ARCANITE, at(0)), cd.Made(ARCANITE, at(3))], [seen], 4) == [
        at(47),
        at(50),
    ]
    assert _ends([cd.Made(ARCANITE, at(0), 2)], [seen], 4) == [at(47), at(47)]
    # the nearest one: what is left over is the craft of 9 h, not the booked one of 10 h
    booked = [cd.Made(ARCANITE, at(9)), cd.Made(ARCANITE, at(10))]
    assert _ends(booked, [cd.Made(ARCANITE, at(10), guid="A")], 11) == [at(56), at(57)]
    # written down the next day, with that day's time: still the cast that the addon saw
    assert _ends([cd.Made(ARCANITE, at(20))], [seen], 21) == [at(47)]
    # but the other's of 17 hours before the cast is another one
    assert _ends([cd.Made(ARCANITE, at(-17))], [seen], 1) == [at(30), at(47)]
    # and so is one after that cooldown
    assert _ends([cd.Made(ARCANITE, at(60))], [seen], 61) == [at(107)]


def test_who_said_so() -> None:
    seen, water = cd.Made(ARCANITE, at(0), guid="A"), cd.Made(TO_WATER, at(10))

    def by(ledger: list[cd.Made], casts: list[cd.Made], now: float = 11) -> str | None:
        return cd.waiting(ledger, casts, at(now))["transmute"].by

    assert by([water], []) == "ledger"
    assert by([cd.Made(ARCANITE, at(0))], [seen]) == "addon"  # deleting the trade frees nobody
    assert by([water], [seen]) == "both"
    assert by([water], [seen], 34) == "addon" and by([water], [seen], 48) is None


def test_the_crafts_of_the_last_two_days() -> None:
    """Each once, whoever knows of it (spec 08 section 4, "What the market takes")."""
    casts = [cd.Made(ARCANITE, at(0), guid="A"), cd.Made(ARCANITE, at(47.5), guid="A")]
    ledger = [cd.Made(ARCANITE, at(0)), cd.Made(ARCANITE, at(30), 2), cd.Made(TO_WATER, at(31))]
    made = cd.made(ledger, casts, since=at(0))
    assert made == {9840: [at(30), at(30), at(47.5)], 9944: [at(31)]}
    assert cd.made(ledger, casts, since=at(-1))[9840] == [at(0), at(30), at(30), at(47.5)]


def test_when_one_more_is_ready() -> None:
    w = cd.waiting([cd.Made(ARCANITE, at(0)), cd.Made(TO_WATER, at(10))], [], at(11))["transmute"]
    assert w.ready_at(3) == at(33)  # one can craft now, the next at 33
    assert w.ready_at(2) == at(33)
    assert w.ready_at(1) == at(47)  # one alchemist cannot have made both: the later one counts
    assert w.last.recipe is TO_WATER
    # three evenings of hourly transmutes written down at once by one alchemist
    [w] = cd.waiting([cd.Made(TO_GOLD, at(0), 5)], [], at(0.5)).values()
    assert (len(w.ends), w.ready_at(1)) == (5, at(1))
    [w] = cd.waiting([cd.Made(TO_GOLD, at(0), 10_000)], [], at(2)).values()
    assert (w.ends, w.ready_at(1), w.last.ts) == ((), None, at(0))  # over, but remembered


def test_cooldowns_of_their_own_do_not_hold_the_others() -> None:
    out = cd.waiting([cd.Made(TO_GOLD, at(0)), cd.Made(ARCANITE, at(0))], [], at(0.5))
    assert {k: len(w.ends) for k, w in out.items()} == {"recipe 6020": 1, "transmute": 1}
