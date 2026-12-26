"""The two evenings behind `frontend/src/lib/addon-import.example.json`, the answers that the tests
of the server and those of the page share (spec 13).

On the first one a purchase was booked and another one left out ("For me"). On the second one there
is an entry of every kind and nothing is booked yet. The file was made of these records, so the
import has to answer the same.
"""

from __future__ import annotations

from typing import Any

from fah.addon.model import DAY
from fah.ledger.core import Trade
from tests.addon.records import (
    AGILITY,
    BAG,
    BOLT,
    CLOTH,
    LEATHER,
    POTION,
    SCALE,
    STEW,
    SWORD,
    T0,
    THREAD,
    TUNIC,
    Play,
    trade,
)


def at(hour: int, minute: int, second: int = 0) -> int:
    """Seconds after `T0` of a time (UTC) on the second evening."""
    return (hour - 18) * 3600 + minute * 60 + second


SENDER: dict[str, Any] = {"from": "Alliance Auction House"}  # `from` cannot be an argument's name
BOOKING = 7  # the number of the first evening's booking
BOOKED = T0 - DAY + at(22, 14, 9)  # its time
NOW = T0 + at(21, 20)  # the second evening's upload

# Held before; the booking of the first evening writes trade 298.
HELD = [
    trade(296, -8 * DAY, "buy", 10, 400, sku=POTION),
    trade(297, -8 * DAY, "buy", 5, 100, sku=THREAD),
]
# Logged by hand on the second evening: 7 of the 10 cloth were bought, and the scales were 3,000.
BY_HAND: list[Trade] = [
    trade(311, at(18, 5), "buy", 10, 10_000, sku=CLOTH),
    trade(312, at(18, 6), "buy", 6, 3_100, sku=SCALE),
]


def first_evening() -> tuple[Play, str]:
    """The session, and the record of the purchase that was left out."""
    play = Play(-DAY)
    play.open(-DAY + 5)
    tunic = play.bid(-DAY + at(18, 22, 40), 70, 45_000, 45_000, TUNIC, bonus=AGILITY)
    play.buy(-DAY + at(20, 10), 10, 9_590, CLOTH)
    play.close(-DAY + at(20, 11))
    return play, tunic


def second_evening(before: Play) -> Play:
    play = Play(prev=before)
    play.won(at(18, 0, 5), -DAY + at(20, 10, 5), 10, 9_600, CLOTH)  # corrects what was booked
    play.open(at(18, 0, 8))
    play.buy(at(18, 0, 10), 10, 9_590, BOLT)
    play.buy(at(18, 2), 6, 3_000, SCALE)
    play.buy(at(18, 4, 38), 7, 6_650, CLOTH)
    play.close(at(18, 5, 30))
    play.won(at(18, 6), at(18, 2, 5), 6, 3_000, SCALE)
    play.recipe(at(18, 29, 50), 100, BAG, 1, [(CLOTH, 6)])
    for second in (54, 57, 60):
        play.cast(at(18, 29, second), 100, 1)
    play.shop(at(18, 41, 7), (SCALE, -10, 25, 0, 0))
    play.shop(at(18, 52, 30), (POTION, -10, 30, 0, 0), rise=90)  # seven were drunk
    seen = at(21, 2)
    play.sold(seen, at(19, 2, 40), 12, 2_400, item=LEATHER, **SENDER)
    play.won(seen, at(19, 10, 30), 1, 45_000, SWORD)  # a bid of another computer
    play.sold(seen, at(19, 20, 11), 1, 120_000, name="Tunic of the Owl")
    play.back(seen, at(20, 0), 5, BAG)  # posted before the addon was there
    play.open(at(21, 9, 50))
    play.post(at(21, 10), 1, 50_000, SWORD, [77], dep=3_000)
    play.close(at(21, 11))
    play.add(at(21, 14, 2), "end")
    play.look(at(21, 2, 10), mail=[], purse=116_280)
    play.look(at(21, 13, 55), bags=[(CLOTH, 4), (BAG, 8), (THREAD, 5), (STEW, 3)])
    play.look(at(21, 14, 2), gold=1_550_000)
    return play
